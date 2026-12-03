import spacy

nlp = spacy.load("es_core_news_lg")

texto = """
Juan Pérez García trabaja en la Secretaría de Hacienda
y Crédito Público en la Ciudad de México.
"""

doc = nlp(texto)

for entidad in doc.ents:
    print(f"{entidad.text} -> {entidad.label_}")