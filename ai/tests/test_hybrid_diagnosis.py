import unittest

from ai.diagnostics.hybrid import resolve, functional_key


TRIP = {"intencion": "buscar_viajes", "origen": "Pamplona", "destino": "Cúcuta", "politica": ""}


class HybridTest(unittest.TestCase):
    def test_date_time_and_capacity_grounded_separately(self):
        query = {"fecha_referencia": "2027-12-31", "historial": [], "consulta": (
            "De Pamplona a Cúcuta mañana: salida entre 08:00 y 10:00; llegada hasta 13:00. ¿Quedan 6 cupos?")}
        intent, evidence = resolve(query, TRIP | {"intencion": "consultar_disponibilidad"})
        self.assertEqual((intent["fecha"], intent["desde"], intent["hasta"], intent["llegada_hasta"], intent["pasajeros"]),
                         ("2028-01-01", "08:00", "10:00", "13:00", 6))
        self.assertEqual(evidence["capacity"], {"group_size": None, "minimum_free_seats": 6})
        _, proof = resolve(query | {"consulta": "De Pamplona a Cúcuta: somos 6 pasajeros."}, TRIP)
        self.assertEqual(proof["capacity"], {"group_size": 6, "minimum_free_seats": None})

    def test_history_can_keep_route_and_override_destination(self):
        query = {"fecha_referencia": "2027-01-31", "historial": ["Voy de Pamplona a Toledo el 2027-02-05.",
                 "Corrijo destino: Cúcuta."], "consulta": "¿Qué viajes hay mañana en esa misma ruta?"}
        intent, _ = resolve(query, TRIP | {"destino": "Toledo"})
        self.assertEqual((intent["origen"], intent["destino"], intent["fecha"]), ("Pamplona", "Cúcuta", "2027-02-01"))

    def test_grounding_and_optional_constraints_are_not_invented(self):
        query = {"fecha_referencia": "2028-01-01", "historial": [], "consulta": "¿Qué viajes salen de Pamplona?"}
        intent, _ = resolve(query, TRIP)
        self.assertEqual((intent["intencion"], intent["faltantes"], intent["fecha"], intent["pasajeros"]),
                         ("aclaracion", ["destino"], None, None))

    def test_fixture_compares_search_and_does_not_credit_unrelated_actions(self):
        query = {"fecha_referencia": "2028-01-01", "historial": [], "consulta": "Viajes de Pamplona a Cúcuta mañana."}
        trip, _ = resolve(query, TRIP)
        self.assertEqual(functional_key(query, trip), functional_key(query, trip | {"intencion": "consultar_horarios"}))
        self.assertNotEqual(functional_key(query, trip), functional_key(query, trip | {"fecha": "2028-01-03"}))
        self.assertIsNone(functional_key(query, trip | {"politica": "reserva"}))
