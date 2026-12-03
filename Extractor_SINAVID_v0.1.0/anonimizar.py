"""Local JSON masking. Review output before sharing."""
import argparse
import json
import re
import unicodedata
from pathlib import Path

PATTERNS = {
    'CURP': r'(?<!\w)[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d(?!\w)',
    'RFC': r'(?<!\w)[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}(?!\w)',
    'CORREO': r'[\w.+-]+@[\w.-]+\.[A-Z]{2,}',
    'CLABE': r'(?<!\d)\d{18}(?!\d)',
    'NSS': r'(?<!\d)\d{11}(?!\d)',
}
LABELS = {
    'nombre': 'NOMBRE', 'nombre completo': 'NOMBRE', 'nombre del trabajador': 'NOMBRE',
    'apellido paterno': 'NOMBRE', 'apellido materno': 'NOMBRE', 'apellidos': 'NOMBRE',
    'curp': 'CURP', 'rfc': 'RFC', 'nss': 'NSS', 'numero de seguridad social': 'NSS',
    'correo': 'CORREO', 'correo electronico': 'CORREO', 'email': 'CORREO',
    'telefono': 'TELEFONO', 'celular': 'TELEFONO', 'domicilio': 'DOMICILIO',
    'direccion': 'DOMICILIO', 'fecha de nacimiento': 'NACIMIENTO',
    'numero de empleado': 'EMPLEADO', 'clave de trabajador': 'EMPLEADO', 'clabe': 'CLABE',
    'filename': 'ARCHIVO', 'nombre de archivo': 'ARCHIVO', 'nombre del archivo': 'ARCHIVO',
}

def norm(s):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD', s.lower()) if not unicodedata.combining(c)).replace('_',' ').split())

class Anonimizador:
    def __init__(self, nlp=None):
        self.nlp = nlp
        self.count = 0

    def spans(self, text):
        spans = []
        for kind, pattern in PATTERNS.items():
            spans.extend((m.start(), m.end(), kind) for m in re.finditer(pattern, text, re.I))
        for m in re.finditer(r'(?im)(?:^|[;\n])\s*([^:\n;]{1,65}):[ \t]*([^\n;]+)', text):
            kind = LABELS.get(norm(m[1]))
            if kind:
                spans.append((m.start(2), m.end(2), kind))
        if self.nlp:
            for ent in self.nlp(text).ents:
                if ent.label_ in {'PER', 'PERSON'}:
                    spans.append((ent.start_char, ent.end_char, 'NOMBRE'))
        return spans

    def mask(self, text, spans=None):
        # Mask characters in place so word boundaries and coordinates survive.
        chars = list(text)
        for a,b,_ in self.spans(text) if spans is None else spans:
            self.count += 1
            for i in range(a,b):
                if not chars[i].isspace(): chars[i] = 'X'
        return ''.join(chars)

    def line(self, obj):
        words = obj['words']
        parts = [w['text'] for w in words]
        text = ' '.join(parts)
        masked = self.mask(text)
        offset = 0
        result = {k:self.walk(v,k) for k,v in obj.items() if k not in {'text','words'}}
        result['words'] = []
        for w,part in zip(words,parts):
            item = {k:self.walk(v,k) for k,v in w.items() if k != 'text'}
            item['text'] = masked[offset:offset+len(part)]
            offset += len(part)+1
            result['words'].append(item)
        result['text'] = masked
        return result

    def walk(self, obj, key=''):
        if isinstance(obj, dict):
            if isinstance(obj.get('words'),list) and all(isinstance(w,dict) and isinstance(w.get('text'),str) for w in obj['words']):
                return self.line(obj)
            if isinstance(obj.get('lines'),list) and all(isinstance(l,dict) and isinstance(l.get('words'),list) and all(isinstance(w,dict) and isinstance(w.get('text'),str) for w in l['words']) for l in obj['lines']):
                result = {k:self.walk(v,k) for k,v in obj.items() if k not in {'text','lines'}}
                result['lines'] = [self.line(l) for l in obj['lines']]
                result['text'] = '\n'.join(l['text'] for l in result['lines'])
                return result
            return {k:self.walk(v,k) for k,v in obj.items()}
        if isinstance(obj,list): return [self.walk(v,key) for v in obj]
        if norm(key) in LABELS and isinstance(obj,(str,int,float)) and not isinstance(obj,bool):
            s=str(obj)
            return self.mask(s,[(0,len(s),'CAMPO')])
        if isinstance(obj,str): return self.mask(obj)
        return obj

def main():
    p=argparse.ArgumentParser(description='Enmascara datos personales localmente en JSON')
    p.add_argument('source',nargs='?',type=Path)
    p.add_argument('--output',type=Path)
    p.add_argument('--solo-reglas',action='store_true')
    args=p.parse_args()
    source=args.source or Path(input('Ruta JSON: ').strip().strip('"'))
    output=args.output or source.with_name(source.stem+'_anonimizado.json')
    if source.resolve()==output.resolve(): p.error('La salida debe ser distinta del original')
    nlp=None
    if not args.solo_reglas:
        import spacy
        nlp=spacy.load('es_core_news_md')
    service=Anonimizador(nlp)
    result=service.walk(json.loads(source.read_text(encoding='utf-8-sig')))
    with output.open('x',encoding='utf-8') as f: json.dump(result,f,ensure_ascii=False,indent=2)
    print(f'Archivo: {output}\nCoincidencias enmascaradas: {service.count}. Revisar antes de compartir.')

if __name__=='__main__': main()
