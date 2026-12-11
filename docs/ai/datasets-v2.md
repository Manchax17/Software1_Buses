# Corpus supervisado v2 de TransPamplona

Desde la raíz, generá en un directorio nuevo:

```bash
PYTHONPATH=backend/src python3 -m ai.datasets.generate_v2 --seed 42 --output .ai-lab/corpus-v2
PYTHONPATH=backend/src python3 -m unittest discover -s ai/tests -v
```

`ai/datasets/v2.json` fija los SHA-256. `audit.json` contiene el desglose de integridad. El corpus v1 y sus resultados se conservan sin cambios. El `test.jsonl` de v2 queda separado y sin inferencia; la auditoría estructural comprueba su integridad, no mide modelos.

| Partición | Filas | Categorías | Ventanas completas de salida y llegada | Multiturno | Políticas |
|---|---:|---:|---:|---:|---:|
| Entrenamiento | 5600 | 16 | 350 | 350 | 350 |
| Desarrollo | 200 | 16 | 13 | 12 | 12 |
| Validación | 200 | 16 | 13 | 12 | 12 |
| Prueba final | 200 | 16 | 13 | 12 | 12 |

El entrenamiento cubre los 730 días de referencia de 2027–2028, ocho tipos de campo faltante y tres temas de política (`reserva`, `cancelacion`, `disponibilidad`). Estos temas clasifican preguntas, no generan respuestas de política, precios ni cupos. Las horas son de Bogotá, `fecha` corresponde a la salida y cada ventana tiene límites inclusivos independientes. Los ejemplos simultáneos no cruzan medianoche; la rama web sigue usando el contrato v1.

La semilla 42 produce cero duplicados de texto con historial normalizado, cruces de familias/plantillas y desajustes entre etiqueta y generador. Cada partición tiene 16 marcos de redacción exclusivos (23 familias si se distinguen los subtipos de aclaración). La auditoría exige etiquetas válidas y detecta un cambio aislado de texto o de etiqueta frente a la semilla fijada. Esto no es una revisión humana independiente: los cuatro conjuntos comparten ciudades ficticiamente combinadas, reglas y autoría; frases similares o ambigüedades pueden sobrevivir a la normalización. No hay usuarios, conversaciones reales ni audio; los errores de transcripción son sintéticos. Los resultados no permiten inferir calidad en tráfico real.
