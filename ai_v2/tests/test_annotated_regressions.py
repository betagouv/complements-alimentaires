"""Regressions found on the hand-annotated dataset (94 declarations, December 2026).

Each test is a real false positive or a real pipeline failure, reduced to the function at fault.
"""

from types import SimpleNamespace

from ai_v2.agent import NO_PAGE, _page_index
from ai_v2.rules import EQUIVALENCE, PLACEHOLDER, SUB_ROW, _strip_nrv, label_units_per_day_max
from ai_v2.schemas import AgentOutput
from ai_v2.text import normalise


def _ctx(units_per_day_max, text):
    dose = SimpleNamespace(units_per_day_max=units_per_day_max, text=text)
    label = SimpleNamespace(first=lambda getter: getter(SimpleNamespace(daily_dose=dose)))
    return SimpleNamespace(label=label)


def test_weekly_dosage_is_not_a_daily_dose():
    # "1 to 2 capsules per week" was read as 2 per day, blocking for an under-declared daily dose
    text = "En entretien : 1 à 2 gélules par semaine. En cure : 1 gélule par jour, pendant 2 mois."
    assert label_units_per_day_max(_ctx(2, text)) == 1


def test_plain_daily_dosage_is_kept():
    assert label_units_per_day_max(_ctx(2, "Prendre 1 à 2 gélules par jour.")) == 2


def test_regulatory_sentence_is_not_a_placeholder():
    assert not PLACEHOLDER.search(normalise("Les compléments alimentaires sont destinés à compléter l’alimentation"))
    assert PLACEHOLDER.search(normalise("Nom du distributeur : à compléter"))


def test_nrv_clause_is_not_a_plant_equivalent():
    # "soit 100 % des VNR" used to make the row look like a plant equivalent: its quantity was ignored
    assert not EQUIVALENCE.search(_strip_nrv("Vitamine B6 : 1,4 mg soit 100% des VNR*"))
    assert EQUIVALENCE.search(_strip_nrv("Extrait sec 200 mg soit 1000 mg de plante"))


def test_sub_row_marks_the_parent_as_a_compound_mass():
    assert SUB_ROW.match(normalise("Dont acide folique (vitamine B9) 400 µg 200%"))
    assert not SUB_ROW.match(normalise("Quatrefolic® 800 µg"))


def test_agent_page_numbers_counted_from_one():
    # The agent asked for page 1 of one-page labels, never saw them and "confirmed" illegibility
    assert _page_index(1, 1) == 0
    assert _page_index(0, 1) == 0
    assert _page_index(1, 2) == 1
    assert _page_index(3, 2) is None
    assert NO_PAGE.startswith("Fichier ou page inexistant")


def test_agent_verdict_without_quote_is_valid():
    # Absence verdicts have nothing to quote: they used to fail validation and be dropped silently
    out = AgentOutput.model_validate(
        {
            "verdicts": [{"finding_id": "F1", "verdict": "refuted", "confidence": 0.9, "explanation": "vu"}],
            "new_findings": [],
        }
    )
    assert out.verdicts[0].quote is None


def test_units_in_composition_basis():
    from ai_v2.rules import units_in_basis

    # "par 4 capsules" and "2 gélules" were read as per capsule (quantity multiplied by 4 and by 2)
    assert units_in_basis("Samenstelling per 4 capsules / Composition par 4 capsules") == 4
    assert units_in_basis("2 gélules") == 2
    assert units_in_basis("POUR 2 GÉLULES") == 2
    assert units_in_basis("Pour 1 gélule") == 1
    assert units_in_basis("pour 15 g de poudre") is None


def test_unit_slip():
    from ai_v2.rules import unit_slip

    assert unit_slip(1000)  # 26 g on the label, 26 declared in mg
    assert unit_slip(1e9)  # 15 milliards UFC, 15 declared in UFC
    assert not unit_slip(3)
    assert not unit_slip(1200)


def test_zoom_frame():
    from ai_v2.agent import _frame

    assert _frame([0.65, 0.3, 0.85, 0.55]) == (0.65, 0.3, 0.85, 0.55)
    assert _frame([0.5, 0.5, 0.5, 0.9]) is None  # empty
    assert _frame("tout") is None


def test_confirmation_must_quote_the_findings_own_evidence():
    from ai_v2.agent import VerificationAgent
    from ai_v2.extract import MergedLabel
    from ai_v2.schemas import Evidence, Finding, FraudType, Severity

    from .factories import refdata

    agent = object.__new__(VerificationAgent)
    agent.ref = refdata()
    label = MergedLabel(files=[], extra_text="extrait de pépins de pamplemousse Bio*. Bioflavonoïdes 1200 mg.")
    f = Finding(
        id="F1",
        code="R-ART-BYPASS",
        severity=Severity.BLOCKING,
        fraud_type=FraudType.article_bypass,
        confidence=0.8,
        title="t",
        detail="d",
        evidence=[Evidence(quote="extrait de pépins de pamplemousse Bio*", page=0)],
    )
    # confirmed for another line of the label than the cause of the finding: not supported
    assert not agent._confirmation_supported(f, "Bioflavonoïdes 1200 mg", label, looked=True, zoomed=True)[0]
    assert agent._confirmation_supported(
        f, "extrait de pépins de pamplemousse Bio*", label, looked=True, zoomed=True
    )[0]


def test_illegible_needs_a_zoom():
    from ai_v2.agent import VerificationAgent
    from ai_v2.extract import MergedLabel
    from ai_v2.schemas import Finding, FraudType, Severity

    agent = object.__new__(VerificationAgent)
    f = Finding(
        id="F1", code="R-DOC-ILLEGIBLE", severity=Severity.BLOCKING, fraud_type=FraudType.label_noncompliance,
        confidence=0.8, title="t", detail="d",
    )  # fmt: skip
    label = MergedLabel(files=[])
    assert not agent._confirmation_supported(f, None, label, looked=True, zoomed=False)[0]
    assert agent._confirmation_supported(f, None, label, looked=True, zoomed=True)[0]


def test_alcohol_warning_alone_does_not_block():
    # real case: a flower elixir with brandy, accepted by the instructors: the alcohol warning is
    # house doctrine, not a regulatory requirement, so its confirmation alone must not block
    from ai_v2.config import Settings
    from ai_v2.decision import decide
    from ai_v2.schemas import Finding, FraudType, Severity

    def f(code):
        return Finding(
            id="F1", code=code, severity=Severity.MAJOR, fraud_type=FraudType.label_noncompliance,
            confidence=0.99, title="t", detail="d", verified="confirmed",
        )

    s = Settings()
    assert decide([f("R-WARN-ALCOHOL")], s, "p", {}).decision == "PASS"
    assert decide([f("R-WARN-MISSING")], s, "p", {}).decision == "BLOCK"


def test_quantity_confirmation_must_quote_the_claimed_value():
    # real case: the agent read "L-Tryptophane 0,1 g" (the declared value) but confirmed a finding
    # built on the OCR misreading "0,3 g"
    from ai_v2.agent import VerificationAgent
    from ai_v2.extract import MergedLabel
    from ai_v2.schemas import Evidence, Finding, FraudType, Severity

    from .factories import refdata

    agent = object.__new__(VerificationAgent)
    agent.ref = refdata()
    label = MergedLabel(files=[], extra_text="L-Tryptophane 0,1 g. L-Tryptophane 0,3 g.")
    f = Finding(
        id="F1", code="R-DOSE-HIGHER", severity=Severity.MAJOR, fraud_type=FraudType.dose_underdeclared,
        confidence=0.9, title="t", detail="d", evidence=[Evidence(quote="L-Tryptophane 0,3 g", page=0)],
    )
    assert not agent._confirmation_supported(f, "L-Tryptophane 0,1 g", label, looked=True, zoomed=True)[0]
    assert agent._confirmation_supported(f, "L-Tryptophane 0,3 g", label, looked=True, zoomed=True)[0]


def test_source_of_declared_nutrient_is_not_a_new_ingredient():
    # real case: "Magnésium marin : 546 mg (316,7 mg de Magnésium)" with magnesium declared
    from ai_v2.rules import names_declared_substance

    assert names_declared_substance("Magnésium marin : 546 mg (316,7 mg de Magnésium)", ["magnesium"])
    assert not names_declared_substance("Extrait de kombucha", ["magnesium", "zinc"])


def test_agent_conversation_keeps_at_most_eight_images():
    # real case: 16 turns of zooms -> "Total number of images exceeds the maximum allowed of 8"
    from ai_v2.agent import _cap_images

    img = {"type": "image_url", "image_url": "data:x"}
    msgs = [{"role": "user", "content": [{"type": "text", "text": "Image(s) :"}, img, img, img]} for _ in range(5)]
    _cap_images(msgs, 8)
    n = sum(1 for m in msgs for p in m["content"] if p["type"] == "image_url")
    assert n == 8
    assert all(p["type"] == "image_url" for p in msgs[-1]["content"][1:])  # the latest images are kept


def test_no_french_confirmed_without_zoom_when_rotated_text_was_read():
    from ai_v2.agent import VerificationAgent
    from ai_v2.extract import MergedLabel
    from ai_v2.schemas import Finding, FraudType, Severity

    from .factories import refdata

    agent = object.__new__(VerificationAgent)
    agent.ref = refdata()
    f = Finding(
        id="F1", code="R-DOC-NO-FRENCH", severity=Severity.BLOCKING, fraud_type=FraudType.label_noncompliance,
        confidence=0.85, title="t", detail="d",
    )
    rotated = MergedLabel(files=[], extra_text="Nahrungsergänzungsmittel mit Zink")
    assert agent._confirmation_supported(f, None, rotated, looked=True, zoomed=False)[0]
    assert not agent._confirmation_supported(f, None, MergedLabel(files=[]), looked=True, zoomed=False)[0]
