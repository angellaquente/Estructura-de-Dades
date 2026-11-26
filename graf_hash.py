class GrafHash:

    def __init__(self, ln=None, lv=None, lp=None):
        self._g = {}   
        self._m = 0 
        if ln is not None:
            for x in ln:
                self.insert_vertex(x)
        if lv is not None:
            if lp is None:
                for u, v in lv:
                    self.insert_edge(u, v)
            else:
                for (u, v), p in zip(lv, lp):
                    self.insert_edge(u, v, p)

    def insert_vertex(self, x) -> None:
        if x not in self._g:
            self._g[x] = {}

    def insert_edge(self, n1, n2, p=1) -> None:
        veins1 = self._g[n1]
        if n2 not in veins1:
            self._m += 1
        veins1[n2] = p
        self._g[n2][n1] = p

    def remove_edge(self, n1, n2) -> None:
        veins1 = self._g.get(n1)
        if veins1 is not None and n2 in veins1:
            del veins1[n2]
            del self._g[n2][n1]
            self._m -= 1

    def remove_vertex(self, x) -> None:
        veins = self._g.pop(x, None)
        if veins is not None:
            for y in veins:
                del self._g[y][x]
            self._m -= len(veins)

    def has_edge(self, n1, n2) -> bool:
        veins1 = self._g.get(n1)
        return veins1 is not None and n2 in veins1

    def weight(self, n1, n2):
        veins1 = self._g.get(n1)
        if veins1 is None:
            return None
        return veins1.get(n2)

    def degree(self, x) -> int:
        return len(self._g[x])

    def num_vertices(self) -> int:
        return len(self._g)

    def num_edges(self) -> int:
        return self._m

    def vertices(self):
        return iter(self._g)

    def edges(self, x):
        return iter(self._g[x])


if __name__ == "__main__":
    g = GrafHash(["Sants Est.", "Pl. Sants", "Hostafr."],
                 [["Sants Est.", "Pl. Sants"], ["Pl. Sants", "Hostafr."]],
                 [1585, 511])
    assert g.has_edge("Pl. Sants", "Sants Est.") is True
    assert g.weight("Sants Est.", "Pl. Sants") == 1585
    assert g.degree("Pl. Sants") == 2

    g.insert_vertex("Esp.")
    g.insert_edge("Hostafr.", "Esp.")
    assert g.weight("Esp.", "Hostafr.") == 1
    assert g.num_edges() == 3
    assert sorted(g.edges("Hostafr.")) == ['Esp.', 'Pl. Sants']

    g.remove_vertex("Pl. Sants")
    assert g.has_edge("Sants Est.", "Pl. Sants") is False
    assert g.num_edges() == 1
    assert g.degree("Sants Est.") == 0
    assert sorted(g.vertices()) == ['Esp.', 'Hostafr.', 'Sants Est.']
    print("OK")
