"""Type d'inscription des élèves importés (propriétaire, 29/11/2026, reprise Riziki) : la provenance « RIZIKI » d'un élève
de l'EXCELLENCIA COLLEGE RIZIKI est une réinscription, pas une arrivée d'une autre école."""
from edusync.modules.migration_import.domain.enrollment_kind import enrollment_kind, is_own_school

ECOLE = "EXCELLENCIA COLLEGE RIZIKI"


def test_empty_provenance_is_a_new_pupil():
    assert enrollment_kind(None, ECOLE) == enrollment_kind("  ", ECOLE) == "NEW"


def test_the_school_s_own_name_is_a_reenrollment():
    for p in ("RIZIKI", "riziki", "Riziki ", "EXCELLENCIA COLLEGE RIZIKI", "C.S. RIZIKI", "Excellencia Riziki", "ancien élève", "Réinscription"):
        assert enrollment_kind(p, ECOLE) == "REENROLLMENT", p


def test_another_school_is_an_arrival():
    for p in ("Saint raphael", "APN", "C.S la récompense", "CONSULTANT", "HERO DU CIEL", "COLLEGE", "Saint Augustin", "Complexe scolaire"):
        assert enrollment_kind(p, ECOLE) == "TRANSFER_IN", p


def test_generic_words_never_make_two_schools_the_same():
    assert not is_own_school("COLLEGE SAINT JOSEPH", "COLLEGE SAINT RAPHAEL")
    assert not is_own_school("COMPLEXE SCOLAIRE", "COMPLEXE SCOLAIRE LA GRACE")
    assert is_own_school("LA GRACE", "COMPLEXE SCOLAIRE LA GRACE")
    assert not is_own_school("APN", None)                                          # nom de l'école inconnu : pas de supposition
