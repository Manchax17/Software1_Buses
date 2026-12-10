import unittest

from asistente import contrato, contrato_v2


TRIP = {
    "intencion": "consultar_horarios", "origen": "Pamplona", "destino": "Cúcuta",
    "fecha": "2028-01-01", "desde": "08:00", "hasta": "10:00", "llegada_desde": "11:00",
    "llegada_hasta": "14:00", "pasajeros": 2, "tarifa_maxima_cop": None, "politica": None,
    "faltantes": [],
}


class IntentV2Test(unittest.TestCase):
    def test_v2_accepts_independent_bogota_windows_and_keeps_v1_unchanged(self):
        self.assertEqual(contrato_v2.validate_intent(TRIP), TRIP)
        schema = contrato_v2.load_schema()
        self.assertEqual(set(schema["required"]), set(TRIP))
        self.assertFalse(schema["additionalProperties"])
        self.assertNotIn("llegada_hasta", contrato.load_schema()["properties"])
        with self.assertRaises(ValueError):
            contrato.validate_intent(TRIP)

    def test_shape_and_semantics_are_distinct(self):
        for patch in ({"llegada_hasta": "25:00"}, {"sql": "no"}, {"pasajeros": False}):
            with self.subTest(patch=patch), self.assertRaises(contrato_v2.RepresentationError):
                contrato_v2.validate_intent(TRIP | patch)
        for patch in ({"llegada_hasta": "10:00"}, {"fecha": "2027-02-29"}, {"intencion": "fuera_de_dominio"}):
            with self.subTest(patch=patch), self.assertRaises(contrato_v2.SemanticError):
                contrato_v2.validate_intent(TRIP | patch)

    def test_clarification_can_refer_to_arrival(self):
        partial = TRIP | {"intencion": "aclaracion", "llegada_hasta": None, "faltantes": ["llegada_hasta"]}
        self.assertEqual(contrato_v2.validate_intent(partial), partial)
        with self.assertRaises(contrato_v2.SemanticError):
            contrato_v2.validate_intent(partial | {"llegada_hasta": "14:00"})
