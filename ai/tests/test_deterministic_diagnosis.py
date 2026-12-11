import unittest

from ai.diagnostics.deterministic import infer
from asistente.contrato_v2 import SemanticError


REFERENCE = "2027-12-31"


def query(text, history=()):
    return {"consulta": text, "historial": list(history), "fecha_referencia": REFERENCE}


class DeterministicControlTest(unittest.TestCase):
    def test_direction_and_date_with_no_model_proposal(self):
        intent, evidence = infer(query("Necesito salidas mañana de Pamplona rumbo a Cúcuta."))
        self.assertEqual((intent["origen"], intent["destino"], intent["fecha"], intent["pasajeros"]),
                         ("Pamplona", "Cúcuta", "2028-01-01", None))
        self.assertEqual(evidence["method"], "deterministic")

    def test_preserves_history_route_with_explicit_correction(self):
        intent, _ = infer(query("Quiero esa misma ruta mañana", ["De Pamplona a Toledo", "Corrijo destino: Cúcuta"]))
        self.assertEqual((intent["origen"], intent["destino"], intent["fecha"]), ("Pamplona", "Cúcuta", "2028-01-01"))

    def test_off_domain_policy_and_unauthorized_actions_are_distinct(self):
        for prompt, action, topic in (("Compra los pasajes de Pamplona a Cúcuta", "fuera_de_dominio", None),
            ("¿Cuánto dura una reserva de asiento?", "consultar_politicas", "reserva"),
            ("Escribe un plan de estudio en Pamplona", "fuera_de_dominio", None)):
            with self.subTest(prompt=prompt):
                intent, _ = infer(query(prompt))
                self.assertEqual((intent["intencion"], intent["politica"], intent["origen"]), (action, topic, None))

    def test_inversion_is_rejected_not_reordered(self):
        with self.assertRaisesRegex(SemanticError, "Ventana invertida"):
            infer(query("Viaje de Pamplona a Cúcuta: salida desde 20:00 hasta 05:00."))
