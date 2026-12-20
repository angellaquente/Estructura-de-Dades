"""
RecommenderSystem.py - Student Template for Image Recommendation System

This class implements the recommendation system for Phase 2 and Phase 3 of the project.
It uses CLIP embeddings to find similar images and generate transition paths.

IMPORTANT NOTES FOR STUDENTS:
- Fill in the methods below with your own implementation
- Keep the method signatures exactly as shown (parameters and return types)
- You can add helper methods if needed
- The cosine_similarity function is provided for your convenience


Phases:
- Phase 2: find_similar_images() - Find k most similar images
- Phase 3: find_transition_prompts() - Find path connecting two images
"""

import gc
import heapq
import json
import math
import os
import random
from array import array
from datetime import datetime
from itertools import compress, repeat
from operator import mul

# Paràmetres de l'índex (IVF) i del graf
N_CLUSTERS = 100        # grups de k-means
ITERACIONS = 4          # iteracions de k-means
MOSTRA_KMEANS = 3000    # imatges per entrenar els centroides
N_PROBE = 4             # grups que es miren per cada imatge
K_GUARDATS = 20         # veïns guardats per imatge al preprocess
LLINDAR = 0.70          # similitud mínima per tenir aresta al graf
MARGE = 1e-3            # a prop del llindar es recalcula la similitud exacta
BLOC = 500              # files que es calculen alhora al construir el graf
INF = float("inf")


if hasattr(math, "sumprod"):
    def dot(a, b):
        return math.sumprod(a, b)
else:
    def dot(a, b):
        return sum(map(mul, a, b))


def normalitza(v):
    n = math.sqrt(dot(v, v))
    return [x / n for x in v] if n else list(v)


class Gallery:
    """Minimal result container: find_similar_images() must return an object
    with an `images` attribute holding the list of UUIDs (you can also use your
    own Gallery class, as long as it has `images`)."""

    def __init__(self):
        self.gallery_name = ""
        self.description = ""
        self.created_date = datetime.now().strftime("%Y-%m-%d")
        self.images = []


class RecommenderSystem:
    """
    Recommender system for finding similar images and generating transition paths.

    Attributes:

        vectors_path: Path to the JSON file containing CLIP vectors
    """

    def __init__(self, vectors_path: str, image_data=None, image_id=None):
        """
        Initialize the recommender system by loading CLIP vectors.

        Args:
            vectors_path: Path to JSON file with CLIP embeddings
                         Format: {"vectors": {"uuid": {"image_embedding": [...], "text_embedding": [...] or None}, ...}}
            image_data: (Optional) ImageData instance from Phase 1 for metadata access
            image_id: (Optional) ImageID instance from Phase 1 for UUID mapping
        """
        self.vectors_path = vectors_path
        self.image_data = image_data
        self.image_id = image_id
        with open(vectors_path, "r", encoding="utf-8") as f:
            dades = json.load(f)["vectors"]
        # només ens cal l'embedding d'imatge (els de text no s'usen)
        self.noms = sorted(dades)
        self.posicio = {nom: i for i, nom in enumerate(self.noms)}
        self.vecs = [normalitza(dades[nom]["image_embedding"]) for nom in self.noms]
        del dades
        self.veins = {}         # nom -> llista de veïns ordenada
        self.grup = []          # grup de cada imatge
        self.grups = []         # membres de cada grup
        self.prop = []          # grups més propers de cada imatge
        self.adj = []           # graf: per cada imatge, (veïns, similituds) amb sim >= LLINDAR
        self.veinat = None      # graf per a la Fase 3: veïns de cada imatge
        self.costos = None      # i el cost (1 - sim) de cada aresta
        self.comp = None        # component connexa de cada imatge
        self.prompts = None

    def preprocess(self):
        """
        Preprocess and prepare data structures for efficient queries.

        This method is called once before running Phase 2/3 queries.
        Use it to build indexes or prepare other data structures
        that will speed up similarity computations.

        """
        self._graf()
        vecs = self.vecs
        kmeans_fet = False
        for i, (ids, sims) in enumerate(self.adj):
            if len(ids) >= K_GUARDATS:
                # tots els veïns amb sim >= LLINDAR hi són: els millors són exactes
                millors = heapq.nlargest(K_GUARDATS, range(len(ids)), key=sims.__getitem__)
                self.veins[self.noms[i]] = [self.noms[ids[m]] for m in millors]
                continue
            # poques arestes: es busca amb l'índex IVF (k-means)
            if not kmeans_fet:
                self._kmeans()
                kmeans_fet = True
            cand = [j for g in self.prop[i] for j in self.grups[g] if j != i]
            sims = list(map(dot, repeat(vecs[i]), [vecs[j] for j in cand]))
            millors = heapq.nlargest(K_GUARDATS, range(len(cand)), key=sims.__getitem__)
            self.veins[self.noms[i]] = [self.noms[cand[m]] for m in millors]
        self._prepara_cami()
        self._carrega_prompts()
        # Les estructures del preprocess ja no canvien: es treuen del recol·lector
        # de memòria perquè no les hagi de recórrer durant les consultes.
        gc.collect()
        gc.freeze()

    def _prepara_cami(self):
        """Prepara la Fase 3: veïns de cada imatge ordenats per cost (1 - sim) i components."""
        veinat, costos = [], []
        for ids, sims in self.adj:
            ordre = sorted(range(len(ids)), key=sims.__getitem__, reverse=True)
            veinat.append(array("i", [ids[k] for k in ordre]))
            # (imatges repetides poden donar sim una mica > 1: el cost mai és negatiu)
            costos.append(array("d", [max(0.0, 1.0 - sims[k]) for k in ordre]))
        self.veinat, self.costos = veinat, costos
        self.adj = []
        # components connexes (si a i b no hi estan junts, no hi ha camí)
        comp = [-1] * len(veinat)
        for s in range(len(veinat)):
            if comp[s] < 0:
                comp[s] = s
                pila = [s]
                while pila:
                    for j in veinat[pila.pop()]:
                        if comp[j] < 0:
                            comp[j] = s
                            pila.append(j)
        self.comp = comp

    def _graf(self):
        """Graf de similitud complet (arestes amb sim >= LLINDAR) entre totes les imatges.

        Calcular els 50 milions de productes escalars un a un és massa lent, així que
        es fan amb enters grans: els vectors es passen a enters de 16 bits i, per cada
        dimensió, els valors de totes les imatges s'empaqueten en un sol enter (64 bits
        per imatge). Multiplicar aquest enter per la component d'una imatge i sumar
        per totes les dimensions dona, de cop, el producte escalar amb totes les altres.
        Python fa aquestes operacions en C. Prop del llindar es recalcula en coma flotant."""
        vecs = self.vecs
        n = len(vecs)
        dim = len(vecs[0])
        m = max(max(map(abs, v)) for v in vecs) or 1.0
        escala = 32767.0 / m
        escala2 = escala * escala
        q = [[round(x * escala) for x in v] for v in vecs]
        desplac = 32768                     # perquè els valors empaquetats siguin positius
        fons = 1 << 42                      # cap casella pot quedar negativa
        columnes = [array("Q", [q[j][d] + desplac for j in range(n)]) for d in range(dim)]
        sumes = [sum(fila) for fila in q]
        ids = [array("i") for _ in range(n)]
        sims = [array("d") for _ in range(n)]
        for inici in range(0, n, BLOC):
            mida = n - inici
            paquets = [int.from_bytes(c[inici:].tobytes(), "little") for c in columnes]
            uns = int.from_bytes(array("Q", [1]).tobytes() * mida, "little")
            for i in range(inici, min(inici + BLOC, n)):
                acc = fons * uns
                for a, p in zip(q[i], paquets):
                    acc += a * p
                base = desplac * sumes[i] + fons
                minim = math.ceil((LLINDAR - MARGE) * escala2) + base
                fila = array("Q")
                fila.frombytes(acc.to_bytes(8 * mida, "little"))
                vi = vecs[i]
                for j in compress(range(inici, n), map(minim.__le__, fila)):
                    if j <= i:
                        continue
                    s = (fila[j - inici] - base) / escala2
                    if s < LLINDAR + MARGE:
                        s = dot(vi, vecs[j])
                        if s < LLINDAR:
                            continue
                    ids[i].append(j)
                    sims[i].append(s)
                    ids[j].append(i)
                    sims[j].append(s)
        self.adj = list(zip(ids, sims))

    def _kmeans(self):
        """Agrupa els vectors amb k-means (índex IVF)."""
        vecs = self.vecs
        n = len(vecs)
        c = min(N_CLUSTERS, n)
        rnd = random.Random(0)
        mostra = rnd.sample(range(n), min(MOSTRA_KMEANS, n))
        cent = [vecs[i] for i in rnd.sample(mostra, c)]
        for _ in range(ITERACIONS):
            sumes = [[0.0] * len(vecs[0]) for _ in range(c)]
            for i in mostra:
                s = list(map(dot, repeat(vecs[i]), cent))
                g = s.index(max(s))
                sumes[g] = list(map(float.__add__, sumes[g], vecs[i]))
            cent = [normalitza(s) if any(s) else cent[g] for g, s in enumerate(sumes)]
        # assignació final de totes les imatges
        self.grups = [[] for _ in range(c)]
        self.grup = []
        self.prop = []
        for i, v in enumerate(vecs):
            s = list(map(dot, repeat(v), cent))
            ordre = heapq.nlargest(N_PROBE, range(c), key=s.__getitem__)
            self.grup.append(ordre[0])
            self.grups[ordre[0]].append(i)
            self.prop.append(ordre)

    def _carrega_prompts(self):
        """Diccionari nom d'arxiu (sense .png) -> prompt, a partir d'ImageData."""
        self.prompts = {}
        if self.image_data is None:
            return
        for uuid in self.image_data.get_uuids():
            arxiu = self.image_data.get_filename(uuid)
            if arxiu:
                nom = os.path.splitext(os.path.basename(str(arxiu)))[0]
                self.prompts[nom] = self.image_data.get_prompt(uuid)

    @staticmethod
    def cosine_similarity(vec_a, vec_b):
        """
        Compute cosine similarity between two vectors.

        Cosine similarity measures the angle between vectors:
        - 1.0 = identical direction (very similar)
        - 0.0 = perpendicular (not related)
        - -1.0 = opposite direction (very different)

        Args:
            vec_a: First vector (list of floats)
            vec_b: Second vector (list of floats)

        Returns:
            float: Cosine similarity score between -1.0 and 1.0

        Formula:
            similarity = (a · b) / (||a|| * ||b||)
            where · is dot product and ||a|| is the magnitude (norm) of vector a

        Implementation tips:
        - Handle edge cases: empty vectors, zero norms
        """
        # Calculate dot product
        dot = sum(a * b for a, b in zip(vec_a, vec_b))

        # Calculate magnitudes (norms)
        norm_a = sum(a * a for a in vec_a) ** 0.5
        norm_b = sum(b * b for b in vec_b) ** 0.5

        # Return similarity (handle division by zero)
        return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0

    def find_similar_images(self, query_uuid: str, k: int = 10) -> Gallery:
        """
        Find k most similar images to a query image.

        PHASE 2: This is the main evaluation method for Phase 2.

        Args:
            query_uuid: UUID of the query image
            k: Number of similar images to return (default 10)

        Returns:
            Gallery object with images field containing top-k similar UUIDs
            ordered from most to least similar
        """
        gallery = Gallery()
        veins = self.veins.get(query_uuid)
        if veins is None or k > len(veins):
            veins = self._busca(query_uuid, k)
        gallery.images = veins[:k]
        return gallery

    def _busca(self, nom, k):
        """Cerca exacta (per si la imatge no és al preprocess o k és gran)."""
        i = self.posicio.get(nom)
        if i is None:
            return []
        sims = list(map(dot, repeat(self.vecs[i]), self.vecs))
        sims[i] = -2.0
        return [self.noms[j] for j in heapq.nlargest(k, range(len(sims)), key=sims.__getitem__)]

    def find_transition_prompts(self, uuid_1: str, uuid_2: str) -> list:
        """
        Find a transition path of prompts connecting two images.

        PHASE 3: This is the main evaluation method for Phase 3.

        Args:
            uuid_1: Starting image UUID
            uuid_2: Destination image UUID

        Returns:
            List of prompts describing the visual transition from uuid_1 to uuid_2
            First element should be prompt of uuid_1, last should be prompt of uuid_2
            Length of list represents number of transition steps
        """
        a = self.posicio.get(uuid_1)
        b = self.posicio.get(uuid_2)
        if a is None or b is None:
            return []
        if a == b:
            return [self._prompt(uuid_1)]
        cami = self._cami(a, b)
        return [self._prompt(self.noms[i]) for i in cami]

    def _cami(self, a, b):
        """Camí mínim de a a b en el graf (arestes amb similitud >= LLINDAR, cost 1 - sim)."""
        if self.veinat is None:
            self._graf()
            self._prepara_cami()
        cami = self._dijkstra(a, b)
        if cami is None:
            # sense camí: la imatge més propera a tots dos fa de pont
            vecs = self.vecs
            suma = list(map(float.__add__, map(dot, repeat(vecs[a]), vecs),
                            map(dot, repeat(vecs[b]), vecs)))
            suma[a] = suma[b] = -9.0
            return [a, suma.index(max(suma)), b]
        return cami

    def _dijkstra(self, a, b):
        """Dijkstra bidireccional amb poda (None si no hi ha camí).

        Una cerca surt de a i una altra de b (el graf és simètric). Avança cada cop
        la que porta menys feina feta, i s'atura quan ja no es pot millorar el millor
        camí trobat. Poda: tot node encara no tancat per l'altra cerca és com a mínim
        a distància 'top' (el mínim de la seva cua), així que des de u només val la
        pena mirar arestes amb d + w + top < millor. Com que els veïns estan ordenats
        per cost, en trobar la primera aresta massa cara es deixa de mirar."""
        if self.comp[a] != self.comp[b]:
            return None
        veinat, costos = self.veinat, self.costos
        n = len(veinat)
        dist = ([INF] * n, [INF] * n)
        dist[0][a] = 0.0
        dist[1][b] = 0.0
        anterior = ([-1] * n, [-1] * n)
        fets = (bytearray(n), bytearray(n))
        cues = ([(0.0, a)], [(0.0, b)])
        feina = [0, 0]
        millor = INF
        trobada = -1
        push, pop = heapq.heappush, heapq.heappop
        while cues[0] and cues[1]:
            if cues[0][0][0] + cues[1][0][0] >= millor:
                break
            c = 0 if feina[0] <= feina[1] else 1
            d, u = pop(cues[c])
            fc = fets[c]
            if fc[u]:
                continue
            fc[u] = 1
            dc, ac, cua = dist[c], anterior[c], cues[c]
            altra = dist[1 - c]
            if d + altra[u] < millor:
                millor = d + altra[u]
                trobada = u
            top = cues[1 - c][0][0] if cues[1 - c] else 0.0
            limit = millor - d - top
            mirats = 1
            for j, w in zip(veinat[u], costos[u]):
                if w >= limit:
                    break
                mirats += 1
                nd = d + w
                if nd < dc[j]:
                    dc[j] = nd
                    ac[j] = u
                    push(cua, (nd, j))
                    if nd + altra[j] < millor:
                        millor = nd + altra[j]
                        trobada = j
                        limit = millor - d - top
            feina[c] += mirats
        if trobada < 0:
            return None
        cami = [trobada]
        while cami[-1] != a:
            cami.append(anterior[0][cami[-1]])
        cami.reverse()
        while cami[-1] != b:
            cami.append(anterior[1][cami[-1]])
        return cami

    def _prompt(self, nom):
        if self.prompts is None:
            self._carrega_prompts()
        p = self.prompts.get(nom)
        return str(p) if p is not None else "None"
