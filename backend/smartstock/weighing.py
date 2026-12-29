"""Transforme un poids brut et bruité en événements de stock.

Trois pièges réels d'une balance en cuisine :
- le poids oscille pendant qu'on se sert : on attend qu'il soit stable ;
- on soulève le bac pour l'emmener au plan de travail : 0 kg ne veut pas dire « tout consommé » ;
- le zéro dérive de quelques grammes : sous un pas minimal, on ne compte rien, mais on garde
  l'ancienne référence pour que plusieurs petites prises finissent par compter.
"""
from collections import deque
from dataclasses import dataclass, field


@dataclass
class ScaleTracker:
    capacity_kg: float
    tare_kg: float
    net_kg: float | None = None
    window: int = 3
    lifted: bool = False
    _buf: deque = field(default_factory=deque)

    @property
    def tolerance(self) -> float:
        return max(0.002 * self.capacity_kg, 0.01)

    @property
    def min_step(self) -> float:
        return max(0.0025 * self.capacity_kg, 0.015)

    def push(self, gross_kg: float) -> float | None:
        """Renvoie la variation de poids net si un nouveau palier stable est atteint."""
        self._buf.append(gross_kg)
        if len(self._buf) > self.window:
            self._buf.popleft()
        if len(self._buf) < self.window or max(self._buf) - min(self._buf) > self.tolerance:
            return None
        stable = sorted(self._buf)[self.window // 2]
        if stable < self.tare_kg * 0.5:
            self.lifted = True
            return None
        self.lifted = False
        net = max(stable - self.tare_kg, 0.0)
        if self.net_kg is None:
            self.net_kg = net
            return None
        delta = net - self.net_kg
        if abs(delta) < self.min_step:
            return None
        self.net_kg = net
        return delta
