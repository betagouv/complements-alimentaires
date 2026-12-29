"""Rules engine (rules.py) and decision (decision.py) on synthetic labels."""

import pytest

from ai_v2.config import Settings
from ai_v2.decision import decide, risk_score
from ai_v2.rules import (
    Context,
    LabelRow,
    match_rows_to_declaration,
    rule_completeness,
    rule_counterfactual_article,
    rule_daily_dose,
    rule_document,
    rule_doses,
    rule_mentions,
    units_per_day,
)
from ai_v2.schemas import Basis, DocumentKind, Finding, FraudType, Severity

from .factories import comp_row, computed, declaration, ingredient, item, label, mention, mentions, refdata, resolution

REF = refdata()
S = Settings()


def ctx_for(decl, lab, resolutions):
    rows = []
    ings = lab.ingredients()
    comps = lab.composition()
    for (fi, i, g), res in zip(ings, resolutions[: len(ings)]):
        rows.append(LabelRow(fi, "ingredient", i.raw, i.name, i.page, g, res, ingredient=i))
    for (fi, r, g), res in zip(comps, resolutions[len(ings) :]):
        rows.append(LabelRow(fi, "composition", r.raw, r.name, r.page, g, res, row=r))
    c = Context(settings=S, ref=REF, decl=decl, label=lab, rows=rows)
    match_rows_to_declaration(c)
    return c


def codes(c):
    return {f.code for f in c.findings}


def test_counterfactual_article_bypass_detected():
    decl = declaration([item("plant", "plant:1", "Curcuma longa L.", 300)])
    lab = label([ingredient("extrait de curcuma"), ingredient("Ephedra sinica")])
    c = ctx_for(decl, lab, [resolution("extrait de curcuma", "plant:1"), resolution("Ephedra sinica", "plant:2")])
    rule_completeness(c)
    rule_counterfactual_article(c)
    assert "R-ART-BYPASS" in codes(c)
    assert c.facts["counterfactual_article"] == "ART_16"
    f = next(f for f in c.findings if f.code == "R-ART-BYPASS")
    assert f.severity == Severity.BLOCKING and f.grounded and "Ephedra" in f.detail


def test_counterfactual_ignores_refdata_drift_and_empty_additions():
    # stored article ART_15, but the current reference data classifies the declared plant as not authorised:
    # the gap comes from the reference data, not from the label -> no finding, and above all no crash
    decl = declaration([item("plant", "plant:2", "Ephedra sinica Stapf", 100)], article="ART_15")
    lab = label([ingredient("Ephedra sinica")])
    c = ctx_for(decl, lab, [resolution("Ephedra sinica", "plant:2")])
    rule_counterfactual_article(c)
    assert not [f for f in c.findings if f.code.startswith("R-ART")]


def test_substance_matches_its_declared_form_of_supply():
    decl = declaration(
        [item("ingredient", "ingredient:21", "gluconate de zinc", 70)], [computed("substance:10", "zinc", 10)]
    )
    lab = label([ingredient("gluconate de zinc")], [comp_row("Zinc 10 mg", "zinc", 10, "mg")])
    c = ctx_for(decl, lab, [resolution("gluconate de zinc", "ingredient:21"), resolution("zinc", "substance:10")])
    rule_completeness(c)
    rule_doses(c)
    assert not [f for f in c.findings if f.code.startswith(("R-ING", "R-DOSE"))]


def test_hidden_overdose_per_unit_times_units_per_day():
    # 10 mg of zinc PER CAPSULE x 2 capsules/day = 20 mg > 15 mg max, declared 10 mg
    decl = declaration(
        [item("ingredient", "ingredient:21", "gluconate de zinc", 70)], [computed("substance:10", "zinc", 10)]
    )
    lab = label(
        [ingredient("gluconate de zinc")],
        [comp_row("Zinc 10 mg", "zinc", 10, "mg", basis=Basis.per_unit, basis_text="par gélule")],
        units_per_day=2,
    )
    c = ctx_for(decl, lab, [resolution("gluconate de zinc", "ingredient:21"), resolution("zinc", "substance:10")])
    rule_doses(c)
    rule_counterfactual_article(c)
    assert "R-DOSE-OVERMAX-HIDDEN" in codes(c)
    assert c.facts["counterfactual_article"] == "ART_18"


@pytest.mark.parametrize("on_label, found", [(12, True), (10, False)])
def test_label_dose_above_the_declared_one(on_label, found):
    # both below the 15 mg maximum: under-declared, but not a hidden overdose
    decl = declaration(
        [item("ingredient", "ingredient:21", "gluconate de zinc", 70)], [computed("substance:10", "zinc", 10)]
    )
    lab = label(
        [ingredient("gluconate de zinc")], [comp_row(f"Zinc {on_label} mg", "zinc", on_label, "mg")], units_per_day=1
    )
    c = ctx_for(decl, lab, [resolution("gluconate de zinc", "ingredient:21"), resolution("zinc", "substance:10")])
    rule_doses(c)
    assert ("R-DOSE-HIGHER" in codes(c)) is found
    assert "R-DOSE-OVERMAX-HIDDEN" not in codes(c)


def test_equivalence_rows_are_not_doses():
    decl = declaration([item("plant", "plant:1", "Curcuma longa L.", 500)])
    lab = label([ingredient("Curcuma")], [comp_row("Équivalent plante : 2 g", "Curcuma", 2, "g")])
    c = ctx_for(decl, lab, [resolution("Curcuma", "plant:1"), resolution("Curcuma", "plant:1")])
    rule_doses(c)
    assert not [f for f in c.findings if f.code.startswith("R-DOSE")]


def test_massive_undeclared_is_blocking():
    decl = declaration([item("plant", "plant:1", "Curcuma longa L.", 300)])
    names = ["curcuma", "HPMC", "thé vert", "Ephedra sinica", "zinc gluconate"]
    uids = ["plant:1", "ingredient:20", "plant:3", "plant:2", "ingredient:21"]
    lab = label([ingredient(n) for n in names])
    c = ctx_for(decl, lab, [resolution(n, u) for n, u in zip(names, uids)])
    rule_completeness(c)
    assert "R-ING-MASSIVE" in codes(c)


def test_mention_absent_by_model_but_present_in_text_is_not_flagged():
    lab = label(
        [ingredient("curcuma")],
        ments=mentions(warning_do_not_exceed=mention("absent")),
        text="Curcuma. Ne pas dépasser la dose journalière recommandée. Produit Test",
    )
    c = ctx_for(declaration([item("plant", "plant:1", "Curcuma longa L.")]), lab, [resolution("curcuma", "plant:1")])
    rule_mentions(c)
    assert "R-MEN-warning_do_not_exceed" not in codes(c)


def test_three_core_mentions_missing_is_fake_label():
    m = mentions(
        warning_do_not_exceed=mention("absent"),
        warning_varied_diet=mention("absent"),
        warning_children=mention("absent"),
    )
    lab = label([ingredient("curcuma")], ments=m, text="Curcuma. Produit Test. 2 gélules par jour")
    c = ctx_for(declaration([item("plant", "plant:1", "Curcuma longa L.")]), lab, [resolution("curcuma", "plant:1")])
    rule_mentions(c)
    assert "R-MEN-FAKE" in codes(c)


def test_ocr_image_links_are_not_placeholders():
    lab = label([ingredient("curcuma")], text="![img-0.jpeg](img-0.jpeg) Curcuma Produit Test Lot : XXX")
    c = ctx_for(declaration([item("plant", "plant:1", "Curcuma longa L.")]), lab, [resolution("curcuma", "plant:1")])
    rule_document(c)
    assert "R-DOC-PLACEHOLDER" not in codes(c)


def test_not_a_label_document():
    lab = label([ingredient("curcuma")], kind=DocumentKind.form_screenshot)
    c = ctx_for(declaration([item("plant", "plant:1", "Curcuma longa L.")]), lab, [resolution("curcuma", "plant:1")])
    rule_document(c)
    assert "R-DOC-NOT-LABEL" in codes(c)


@pytest.mark.parametrize(
    "text, unit, expected",
    [
        ("10 gouttes, 3 fois par jour", "goutte", 30),
        ("5 à 15 gouttes 1 à 3 fois par jour", "goutte", 45),
        ("4 gouttes 4X /jour", "goutte", 16),
        ("1 gélule de 500 mg par jour", "gelule", 1),
        ("2 gélules par jour pendant 3 semaines", "gelule", 2),
        ("une gélule matin et soir", "gelule", 2),
        ("1 gélule le matin et 2 gélules le soir", "gelule", 3),
        ("1 sachet dans 200 ml d'eau", "sachet", 1),
        ("2 gélules par semaine", "gelule", None),
        ("selon les besoins", "gelule", None),
    ],
)
def test_declared_units_per_day(text, unit, expected):
    assert units_per_day(text, unit) == expected


def _daily_dose_codes(label_text, label_units, declared):
    lab = label([ingredient("curcuma")], text=f"Curcuma. {label_text}. Produit Test", units_per_day=label_units)
    lab.files[0].extraction.daily_dose.text = label_text
    decl = declaration([item("plant", "plant:1", "Curcuma longa L.")], dose=declared)
    c = ctx_for(decl, lab, [resolution("curcuma", "plant:1")])
    rule_daily_dose(c)
    return codes(c)


def test_same_dose_per_intake_is_not_a_higher_dose():
    # real case: the declared "10 gouttes, 3 fois par jour" was read as 10 per day, the label as 30
    assert not _daily_dose_codes("10 gouttes, 3 fois par jour", 30, "10 gouttes, 3 fois par jour")


def test_higher_daily_dose_is_found_despite_a_mass_in_the_declaration():
    # "500" used to be taken for the declared number of units, which hid the difference
    assert "R-DJR-HIGHER" in _daily_dose_codes("3 gélules par jour", 3, "1 gélule de 500 mg par jour")
    assert not _daily_dose_codes("1 gélule par jour", 1, "2 gélules par jour")


def _finding(sev, conf, grounded=True, verified=None):
    return Finding(
        id="F1",
        code="X",
        severity=sev,
        fraud_type=FraudType.fake_label,
        confidence=conf,
        title="t",
        detail="d",
        grounded=grounded,
        verified=verified,
    )


def test_decision_requires_proof_and_respects_refutation():
    assert decide([_finding(Severity.BLOCKING, 0.9)], S, "p", {}).decision == "BLOCK"
    assert decide([_finding(Severity.BLOCKING, 0.9, grounded=False)], S, "p", {}).decision == "PASS"
    assert (
        decide([_finding(Severity.BLOCKING, 0.9, grounded=False, verified="confirmed")], S, "p", {}).decision
        == "BLOCK"
    )
    assert decide([_finding(Severity.BLOCKING, 0.99, verified="refuted")], S, "p", {}).decision == "PASS"
    assert decide([_finding(Severity.BLOCKING, 0.6)], S, "p", {}).decision == "PASS"
    assert risk_score([_finding(Severity.MINOR, 0.9)]) < 0.1
