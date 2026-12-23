"""Regressions found on the hand-annotated dataset (94 declarations, December 2026).

Each test is a real false positive or a real pipeline failure, reduced to the function at fault.
"""

from types import SimpleNamespace

from ai_v2.rules import EQUIVALENCE, PLACEHOLDER, SUB_ROW, _strip_nrv, label_units_per_day_max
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


def test_source_of_declared_nutrient_is_not_a_new_ingredient():
    # real case: "Magnésium marin : 546 mg (316,7 mg de Magnésium)" with magnesium declared
    from ai_v2.rules import names_declared_substance

    assert names_declared_substance("Magnésium marin : 546 mg (316,7 mg de Magnésium)", ["magnesium"])
    assert not names_declared_substance("Extrait de kombucha", ["magnesium", "zinc"])
