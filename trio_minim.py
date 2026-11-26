class GrafMatriu:
    """Matriu d'adjacència on cada fila és un enter de n bits.
    El bit j de la fila i val 1 si i i j són veïns. Consulta O(1)."""

    def __init__(self, n):
        self.n = n
        self.files = [0] * n

    def insert_edge(self, i, j):
        self.files[i] |= 1 << j
        self.files[j] |= 1 << i

    def has_edge(self, i, j):
        return (self.files[i] >> j) & 1 == 1

    def veins_comuns(self, i, j):
        # AND de dues files: tots els veïns comuns de cop
        return self.files[i] & self.files[j]


def minTrioDegree(n: int, edges: list[list[int]]) -> int:
    # Grau de cada node (nodes 1..n)
    grau = [0] * (n + 1)
    for u, v in edges:
        grau[u] += 1
        grau[v] += 1

    # Renumerem els nodes per grau creixent: el node amb índex 0 és
    # el de grau més petit. Així, el bit més baix d'un conjunt de veïns
    # comuns és el veí comú de grau mínim.
    ordre = sorted(range(1, n + 1), key=lambda x: grau[x])
    pos = [0] * (n + 1)
    for i, x in enumerate(ordre):
        pos[x] = i
    grau_pos = [grau[x] for x in ordre]

    m = GrafMatriu(n)
    for u, v in edges:
        m.insert_edge(pos[u], pos[v])

    # Grau del trio {u, v, w} = grau(u) + grau(v) + grau(w) - 6
    # (les 3 arestes internes es compten dues vegades cadascuna).
    # Per a cada aresta u-v, el millor tercer node és el veí comú de
    # grau mínim, és a dir, el bit més baix de veins_comuns.
    millor = -1
    for u, v in edges:
        a, b = pos[u], pos[v]
        comuns = m.veins_comuns(a, b)
        if comuns:
            w = (comuns & -comuns).bit_length() - 1
            g = grau_pos[a] + grau_pos[b] + grau_pos[w] - 6
            if millor == -1 or g < millor:
                millor = g
    return millor


if __name__ == "__main__":
    assert minTrioDegree(6, [[1, 2], [1, 3], [2, 3], [1, 4], [2, 5],
                             [3, 6], [4, 5], [5, 6]]) == 3
    assert minTrioDegree(7, [[1, 2], [2, 3], [3, 1], [3, 4], [4, 5],
                             [5, 6], [6, 4], [6, 7]]) == 1
    assert minTrioDegree(2, []) == -1
    print("OK")
