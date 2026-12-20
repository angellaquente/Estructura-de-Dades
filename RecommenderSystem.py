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
from array import array
from itertools import compress, repeat
from operator import mul

LLINDAR = 0.70          # similitud mínima per tenir aresta al graf (Fase 3)
K_GUARDATS = 10         # veïns que es guarden per imatge (Fase 2)
MARGE = 1e-3            # a prop del llindar es recalcula la similitud exacta
BLOC = 500              # files que es calculen amb els mateixos enters empaquetats
DESPLAC = 32768         # se suma als valors de 16 bits perquè siguin positius
FONS = 1 << 42          # valor inicial de cada casella de 64 bits: mai queda negativa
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
    """Resultat de find_similar_images(): només cal l'atribut `images`."""

    def __init__(self, images=None):
        self.images = images if images is not None else []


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
        self.veins = {}         # Fase 2: nom -> els K_GUARDATS més semblants, en ordre
        self.veinat = []        # Fase 3: veïns de cada imatge al graf, del més semblant al menys
        self.costos = []        # i el cost (1 - sim) de cada aresta, en el mateix ordre
        self.comp = []          # component connexa de cada imatge
        self.prompts = []       # prompt de cada imatge

    def preprocess(self):
        """
        Preprocess and prepare data structures for efficient queries.

        This method is called once before running Phase 2/3 queries.
        Use it to build indexes or prepare other data structures
        that will speed up similarity computations.

        """
        self._graf()
        self._components()
        self._carrega_prompts()
        # Les estructures del preprocess ja no canvien: es treuen del recol·lector
        # de memòria perquè no les hagi de recórrer durant les consultes.
        gc.collect()
        gc.freeze()

    def _graf(self):
        """Calcula la similitud entre totes les parelles d'imatges i en guarda:
        - el graf de la Fase 3: arestes amb sim >= LLINDAR, veïns ordenats per cost;
        - els K_GUARDATS veïns més semblants de cada imatge (Fase 2).

        Fer els 50 milions de productes escalars un a un és massa lent, així que es
        fan amb enters grans: els vectors es passen a enters de 16 bits i, per cada
        dimensió, els valors de totes les imatges s'empaqueten en un sol enter de
        Python (64 bits per imatge). Multiplicar aquest enter per la component d'una
        imatge i sumar per totes les dimensions dona, d'una sola vegada, el producte
        escalar amb totes les altres (Python fa aquestes operacions en C).
        Com que els valors s'han arrodonit, a prop del llindar es recalcula en decimal."""
        vecs = self.vecs
        n = len(vecs)
        escala = 32767.0 / (max(max(map(abs, v)) for v in vecs) or 1.0)
        escala2 = escala * escala
        q = [[round(x * escala) for x in v] for v in vecs]
        columnes = [array("Q", [fila[d] + DESPLAC for fila in q]) for d in range(len(q[0]))]
        bases = [DESPLAC * sum(fila) + FONS for fila in q]

        def empaqueta(inici):
            """Enters empaquetats amb les imatges inici..n-1, i el valor inicial."""
            paquets = [int.from_bytes(c[inici:].tobytes(), "little") for c in columnes]
            uns = int.from_bytes(array("Q", [1]).tobytes() * (n - inici), "little")
            return paquets, FONS * uns

        def fila(i, inici, paquets, acc):
            """sim(i, j) * escala2 + bases[i] per a les imatges j = inici..n-1."""
            for a, p in zip(q[i], paquets):
                acc += a * p
            res = array("Q")
            res.frombytes(acc.to_bytes(8 * (n - inici), "little"))
            return res

        ids = [array("i") for _ in range(n)]
        sims = [array("d") for _ in range(n)]
        for inici in range(0, n, BLOC):
            paquets, acc = empaqueta(inici)
            for i in range(inici, min(inici + BLOC, n)):
                f = fila(i, inici, paquets, acc)
                base = bases[i]
                minim = math.ceil((LLINDAR - MARGE) * escala2) + base
                for j in compress(range(inici, n), map(minim.__le__, f)):
                    if j <= i:
                        continue
                    s = (f[j - inici] - base) / escala2
                    if s < LLINDAR + MARGE:
                        s = dot(vecs[i], vecs[j])
                        if s < LLINDAR:
                            continue
                    ids[i].append(j)
                    sims[i].append(s)
                    ids[j].append(i)
                    sims[j].append(s)
        paquets, acc = None, None
        for i in range(n):
            ordre = sorted(range(len(ids[i])), key=sims[i].__getitem__, reverse=True)
            self.veinat.append(array("i", [ids[i][k] for k in ordre]))
            # (imatges repetides poden donar sim una mica > 1: el cost mai és negatiu)
            self.costos.append(array("d", [max(0.0, 1.0 - sims[i][k]) for k in ordre]))
            ids[i] = sims[i] = None
            millors = self.veinat[i][:K_GUARDATS]
            if len(millors) < K_GUARDATS:
                # menys de K_GUARDATS arestes: es mira la fila sencera
                if paquets is None:
                    paquets, acc = empaqueta(0)
                f = fila(i, 0, paquets, acc)
                f[i] = 0
                millors = heapq.nlargest(K_GUARDATS, range(n), key=f.__getitem__)
            self.veins[self.noms[i]] = [self.noms[j] for j in millors]

    def _components(self):
        """Component connexa de cada imatge (si a i b no hi estan junts, no hi ha camí)."""
        comp = [-1] * len(self.veinat)
        for s in range(len(comp)):
            if comp[s] < 0:
                comp[s] = s
                pila = [s]
                while pila:
                    for j in self.veinat[pila.pop()]:
                        if comp[j] < 0:
                            comp[j] = s
                            pila.append(j)
        self.comp = comp

    def _carrega_prompts(self):
        """Prompt de cada imatge, a partir d'ImageData (el nom és l'arxiu sense .png)."""
        per_nom = {}
        if self.image_data is not None:
            for uuid in self.image_data.get_uuids():
                arxiu = self.image_data.get_filename(uuid)
                if arxiu:
                    nom = os.path.splitext(os.path.basename(str(arxiu)))[0]
                    per_nom[nom] = str(self.image_data.get_prompt(uuid))
        self.prompts = [per_nom.get(nom, "None") for nom in self.noms]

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
        veins = self.veins.get(query_uuid)
        if veins is None or k > len(veins):
            veins = self._busca(query_uuid, k)
        return Gallery(veins[:k])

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
        cami = self._dijkstra(a, b)
        if cami is None:
            # sense camí: la imatge més propera a totes dues fa de pont
            vecs = self.vecs
            suma = list(map(float.__add__, map(dot, repeat(vecs[a]), vecs),
                            map(dot, repeat(vecs[b]), vecs)))
            suma[a] = suma[b] = -9.0
            cami = [a, suma.index(max(suma)), b]
        return [self.prompts[i] for i in cami]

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
