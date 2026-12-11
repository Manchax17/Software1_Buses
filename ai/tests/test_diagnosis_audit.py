import json
import unittest

from ai.diagnostics.audit import metrics
from ai.tests.test_contract_v2 import TRIP


QUERY = {"fecha_referencia": "2028-01-01", "consulta": "Horarios de Pamplona a Cúcuta", "historial": []}


class AuditTest(unittest.TestCase):
    def test_normalized_equivalence_does_not_change_strict_score(self):
        pred = TRIP | {"destino": " CUCUTA ", "fecha": "2028-1-1", "desde": "8:00", "pasajeros": "2"}
        result = metrics(json.dumps(pred), TRIP, QUERY)
        self.assertFalse(result["strict"])
        self.assertTrue(result["normalized"])
        self.assertFalse(result["functional"])
        self.assertFalse(result["fields"]["pasajeros"]["raw_correct"])

    def test_optional_omission_and_empty_are_not_null(self):
        for patch in ({"politica": ""}, {"tarifa_maxima_cop": False}):
            result = metrics(json.dumps(TRIP | patch), TRIP, QUERY)
            self.assertFalse(result["strict"])
            self.assertFalse(result["normalized"])
        omission = {k:v for k,v in TRIP.items() if k != "politica"}
        self.assertEqual(metrics(json.dumps(omission), TRIP, QUERY)["fields"]["politica"]["state"], "omitted")
        self.assertEqual(metrics(json.dumps(TRIP), TRIP, QUERY)["fields"]["politica"]["state"], "null")

    def test_required_field_metric_is_distinct_from_validity(self):
        result = metrics(json.dumps(TRIP | {"desde": "12:00"}), TRIP, QUERY)
        self.assertTrue(result["required"])
        self.assertFalse(result["strict"])
        self.assertFalse(result["functional"])

    def test_boolean_does_not_equal_integer_and_no_duplicate_object_credit(self):
        gold = TRIP | {"pasajeros": 1}
        score = metrics(json.dumps(gold | {"pasajeros": True}), gold, QUERY)
        self.assertFalse(score["fields"]["pasajeros"]["raw_correct"])
        dupe = json.dumps(gold).replace('"pasajeros": 1', '"pasajeros": 2, "pasajeros": 1')
        result = metrics(dupe, gold, QUERY)
        self.assertTrue(result["legacy_strict"])
        self.assertFalse(result["strict"])
        self.assertFalse(result["normalized"])
        self.assertEqual(result["diagnostic"]["layer"], "duplicate_key")
