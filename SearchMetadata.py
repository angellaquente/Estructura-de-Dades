# -*- coding: utf-8 -*-
"""
SearchMetadata.py : ** REQUIRED ** El vostre codi de la classe SearchMetadata.

Aquesta classe s'encarrega de cercar imatges segons criteris basats en metadades.

Funcionalitat:
    - Cercar imatges que continguin una subcadena en les seves metadades
    - Combinar resultats de cerques amb operadors lògics (AND, OR)

Mètodes a implementar:
    - prompt(sub: str) -> list
        Retorna una llista d'UUID de les imatges que contenen 'sub'
        en el camp Prompt.

    - model(sub: str) -> list
        Retorna una llista d'UUID de les imatges que contenen 'sub'
        en el camp Model.

    - seed(sub: str) -> list
        Retorna una llista d'UUID de les imatges que contenen 'sub'
        en el camp Seed.

    - cfg_scale(sub: str) -> list
        Retorna una llista d'UUID de les imatges que contenen 'sub'
        en el camp CFG_Scale.

    - steps(sub: str) -> list
        Retorna una llista d'UUID de les imatges que contenen 'sub'
        en el camp Steps.

    - sampler(sub: str) -> list
        Retorna una llista d'UUID de les imatges que contenen 'sub'
        en el camp Sampler.

    - date(sub: str) -> list
        Retorna una llista d'UUID de les imatges que contenen 'sub'
        en el camp Created_Date.

    - and_operator(list1: list, list2: list) -> list
        Retorna una llista amb els UUID que apareixen en AMBDUES llistes.
        (Intersecció de conjunts)

    - or_operator(list1: list, list2: list) -> list
        Retorna una llista amb els UUID que apareixen en QUALSEVOL de
        les dues llistes, sense duplicats.
        (Unió de conjunts)

Notes:
    - Les cerques són case-sensitive (distingeixen majúscules/minúscules)
    - Utilitzeu str.find() per cercar subcadenes
    - Les llistes retornades poden estar buides
    - Els operadors lògics NO modifiquen les llistes originals
    - Aquests mètodes NO retornen objectes Gallery, sinó llistes simples
"""

from bisect import bisect_right

SEP = "\x00"


class SearchMetadata:

    def __init__(self, image_data=None):
        self.image_data = image_data
        self.index = {}         # getter -> índex del camp

    def _index(self, getter):
        """Índex d'un camp: cada valor diferent amb els seus UUIDs, i tots els
        valors units en un sol text. Es refà només si ImageData ha canviat."""
        versio = getattr(self.image_data, "versio", None)
        guardat = self.index.get(getter)
        if guardat is not None and versio is not None and guardat[0] == versio:
            return guardat
        llegir = getattr(self.image_data, getter)
        per_valor = {}          # valor -> llista d'UUIDs
        for uuid in self.image_data.get_uuids():
            valor = llegir(uuid)
            if valor is not None:
                per_valor.setdefault(str(valor), []).append(uuid)
        valors = list(per_valor)
        inicis = []             # posició on comença cada valor dins el text
        pos = 0
        for v in valors:
            inicis.append(pos)
            pos += len(v) + 1
        text = SEP.join(valors)
        segur = not any(SEP in v for v in valors)
        guardat = (versio, valors, [per_valor[v] for v in valors], inicis, text, segur)
        self.index[getter] = guardat
        return guardat

    def _buscar(self, getter, sub):
        if self.image_data is None or sub is None:
            return []
        sub = str(sub)
        _, valors, uuids, inicis, text, segur = self._index(getter)
        if not valors:
            return []
        if SEP in sub or not segur:
            return [u for v, us in zip(valors, uuids) if sub in v for u in us]
        # es busca dins el text sencer i se salta al valor següent a cada coincidència
        res = []
        pos = text.find(sub)
        while pos != -1:
            i = bisect_right(inicis, pos) - 1
            res.extend(uuids[i])
            if i + 1 >= len(inicis):
                break
            pos = text.find(sub, inicis[i + 1])
        return res

    def _paraules(self):
        """Paraules de l'índex invertit d'ImageData unides en un sol text (separades per espais)."""
        versio = self.image_data.versio
        guardat = self.index.get("paraules")
        if guardat is not None and guardat[0] == versio:
            return guardat
        paraules = list(self.image_data.paraules)
        inicis = []
        pos = 0
        for p in paraules:
            inicis.append(pos)
            pos += len(p) + 1
        guardat = (versio, paraules, inicis, " ".join(paraules), {})
        self.index["paraules"] = guardat
        return guardat

    def prompt(self, sub):
        # Una subcadena sense espais sempre cau dins d'una sola paraula del prompt.
        # ImageData ja té indexades totes les subcadenes curtes de cada paraula.
        trossos = getattr(self.image_data, "trossos", None)
        if trossos is not None:
            uuids = trossos.get(sub)
            if uuids is not None:
                return list(uuids)
        if (sub is None or getattr(self.image_data, "paraules", None) is None
                or str(sub) == "" or any(c.isspace() for c in str(sub))):
            return self._buscar("get_prompt", sub)
        sub = str(sub)
        if trossos is not None and len(sub) <= self.image_data.max_tros:
            return []
        _, paraules, inicis, text, fetes = self._paraules()
        if sub in fetes:
            return list(fetes[sub])
        index = self.image_data.paraules
        res = set()
        pos = text.find(sub)
        while pos != -1:
            i = bisect_right(inicis, pos) - 1
            res.update(index[paraules[i]])
            if i + 1 >= len(inicis):
                break
            pos = text.find(sub, inicis[i + 1])
        res = list(res)
        fetes[sub] = res
        return list(res)

    def model(self, sub):
        return self._buscar("get_model", sub)

    def seed(self, sub):
        return self._buscar("get_seed", sub)

    def cfg_scale(self, sub):
        return self._buscar("get_cfg_scale", sub)

    def steps(self, sub):
        return self._buscar("get_steps", sub)

    def sampler(self, sub):
        return self._buscar("get_sampler", sub)

    def date(self, sub):
        return self._buscar("get_created_date", sub)

    def generated(self, sub):
        return self._buscar("get_generated", sub)

    def dimensions(self, sub="", *args, **kwargs):
        return self._buscar("get_dimensions", sub)

    def and_operator(self, list1, list2=None, *altres):
        conjunts= [set(l or []) for l in (list2,) + altres]
        res= []
        vistos = set()
        for uuid in list1 or []:
            if uuid not in vistos and all(uuid in c for c in conjunts):
                vistos.add(uuid)
                res.append(uuid)
        return res

    
    def or_operator(self, list1, list2=None, *altres):
        res= []
        vistos =set()
        for llista in (list1, list2) + altres:
            for uuid in llista or []:
                if uuid not in vistos:
                    vistos.add(uuid)
                    res.append(uuid)
        return res

    def __str__(self):
        return "SearchMetadata({})".format(self.image_data)
