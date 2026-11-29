"""Bug du 29/11/2026 (reprise Riziki sur le staging) : le modèle officiel du personnel proposait ACTIF / INACTIF / SUSPENDU
dans sa liste déroulante, mais l'analyse n'acceptait que ACTIVE / INACTIVE / SUSPENDED — un fichier rempli avec la liste
du modèle était entièrement refusé.

Règle gardée ici : toute valeur proposée par une liste déroulante d'un modèle officiel (élèves, personnel, reprise
financière) est acceptée telle quelle par l'analyse.
"""
from __future__ import annotations

from io import BytesIO

import pytest
from openpyxl import load_workbook

from edusync.modules.migration_import.api import router as R
from edusync.modules.migration_import.import_contract import (
    REF_SHEET, build_template, normalize_staff_status, read_official_xlsx,
)


class _NoRows:
    """Stands in for the tenant connection: no duplicate, no class, no charge."""
    def execute(self, *a, **k): return self
    def first(self): return None
    def all(self): return []
    def mappings(self): return self


def _template_lists(kind: str) -> dict[str, list[str]]:
    wb = load_workbook(BytesIO(build_template(kind)))
    ref = wb[REF_SHEET]
    out = {}
    for col in ref.iter_cols(values_only=True):
        if col and col[0]:
            out[str(col[0])] = [str(v) for v in col[1:] if v not in (None, '')]
    return out


def _codes(issues) -> set[str]:
    return {i['code'] for i in issues}


@pytest.mark.parametrize('value,expected', [
    ('ACTIF', 'ACTIVE'), ('INACTIF', 'INACTIVE'), ('SUSPENDU', 'SUSPENDED'),
    ('actif', 'ACTIVE'), (' Inactif ', 'INACTIVE'), ('suspendu', 'SUSPENDED'),
    ('ÀCTIF', 'ACTIVE'), ('Suspendû', 'SUSPENDED'),
    ('ACTIVE', 'ACTIVE'), ('inactive', 'INACTIVE'), ('Suspended', 'SUSPENDED'),
    (None, 'ACTIVE'), ('', 'ACTIVE'),
])
def test_staff_status_french_and_english(value, expected):
    assert normalize_staff_status(value) == expected


def test_unknown_staff_status_refused_in_french_with_template_values():
    n, issues = R.analyze_staff_row(_NoRows(), 'sid', {'Matricule*': 'AG1', 'Nom*': 'KABILA', 'Catégorie*': 'ENSEIGNANT', 'Statut': 'RETRAITE'})
    msg = next(i['message'] for i in issues if i['code'] == 'STATUS')
    for word in ('Statut attendu', 'ACTIF', 'INACTIF', 'SUSPENDU', 'RETRAITE'):
        assert word in msg


def test_staff_file_filled_with_the_template_list_is_accepted():
    """Bout en bout sans base : modèle officiel téléchargé → « ACTIF » choisi dans la liste → lecture → analyse."""
    wb = load_workbook(BytesIO(build_template('STAFF')))
    ws = wb['Import personnel']
    headers = [c.value for c in ws[5]]
    for i, status in enumerate(['ACTIF', 'INACTIF', 'SUSPENDU', 'actif'], 6):
        row = {'Matricule*': f'RZ-{i}', 'Nom*': f'AGENT{i}', 'Catégorie*': 'ENSEIGNANT', 'Sexe': 'F', 'Statut': status}
        for j, h in enumerate(headers, 1):
            if h in row:
                ws.cell(i, j, row[h])
    out = BytesIO(); wb.save(out)
    parsed = read_official_xlsx(out.getvalue(), 'STAFF')
    assert len(parsed) == 4
    got = []
    for _, row in parsed:
        n, issues = R.analyze_staff_row(_NoRows(), 'sid', row)
        assert not [i for i in issues if i['level'] == 'ERROR'], issues
        got.append(n['status'])
    assert got == ['ACTIVE', 'INACTIVE', 'SUSPENDED', 'ACTIVE']


def test_every_staff_template_list_value_is_accepted():
    lists = _template_lists('STAFF')
    assert set(lists) == {'Sexe', 'Catégorie*', 'Statut'}
    base = {'Matricule*': 'AG1', 'Nom*': 'KABILA', 'Catégorie*': 'ENSEIGNANT'}
    field_code = {'Sexe': 'GENDER', 'Catégorie*': 'CATEGORY', 'Statut': 'STATUS'}
    for label, values in lists.items():
        assert values, label
        for v in values:
            _, issues = R.analyze_staff_row(_NoRows(), 'sid', {**base, label: v})
            assert field_code[label] not in _codes(issues), (label, v, issues)


def test_every_student_template_list_value_is_accepted():
    lists = _template_lists('STUDENTS')
    # Classe* is added only when the school has classes: their codes (sc.code), matched by lower(code) at analysis.
    assert set(lists) == {'Sexe*'}
    base = {'Nom*': 'A', 'Postnom*': 'B', 'Prénom*': 'C', 'Classe*': '1A'}
    for v in lists['Sexe*']:
        _, issues = R.analyze_row(_NoRows(), 'sid', 'y', {**base, 'Sexe*': v})
        assert 'GENDER' not in _codes(issues), (v, issues)


def test_every_finance_history_template_list_value_is_accepted():
    lists = _template_lists('FINANCE_HISTORY')
    assert set(lists) == {'Devise*'}
    base = {'Année scolaire*': '2025-2026', 'Matricule élève*': 'M1', 'Frais*': 'Minerval', 'Montant*': '10', 'Date paiement*': '01/10/2025'}
    for v in lists['Devise*']:
        _, issues = R.analyze_fin_row(_NoRows(), 'sid', {**base, 'Devise*': v})
        assert 'CURRENCY' not in _codes(issues), (v, issues)
