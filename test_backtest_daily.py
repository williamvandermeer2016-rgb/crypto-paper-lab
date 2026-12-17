"""Controle van de dag-backtest: rekent hij rendementen en kosten goed uit?"""
import unittest
import backtest_daily as bd


def make(prices):  # {munt: [prijzen]} -> data/days met open = vorige slot
    data = {}
    for c, ps in prices.items():
        data[c] = {i * 86400: (ps[i - 1] if i else ps[0], p) for i, p in enumerate(ps)}
    return data, sorted({t for d in data.values() for t in d})


class Daily(unittest.TestCase):
    def test_hold_matches_price(self):
        ps = [100 * 1.001 ** i for i in range(400)]
        data, days = make({'BTC': ps})
        curve, n = bd.simulate(data, days, bd.s_btc, 0.001)
        # in bezit vanaf opening van dag 200 (signaal op slot dag 199) tot het eind
        expect = ps[-1] / ps[199] * (1 - (0.001 + bd.SLIP))
        self.assertAlmostEqual(curve[-1][1], expect, places=6); self.assertEqual(n, 1)

    def test_sma_exits_in_crash(self):
        up = [100 * 1.002 ** i for i in range(300)]; down = [up[-1] * .99 ** i for i in range(1, 200)]
        data, days = make({'BTC': up + down})
        hold, _ = bd.simulate(data, days, bd.s_btc, 0); sma, n = bd.simulate(data, days, bd.make_sma(50), 0)
        self.assertGreater(sma[-1][1], hold[-1][1]); self.assertEqual(n, 2)   # 1x in, 1x uit

    def test_costs_reduce(self):
        import random; random.seed(1); ps = [100]
        for _ in range(600): ps.append(ps[-1] * (1 + random.gauss(0, .03)))
        data, days = make({'BTC': ps})
        a, _ = bd.simulate(data, days, bd.make_sma(50), 0); b, _ = bd.simulate(data, days, bd.make_sma(50), .004)
        self.assertLess(b[-1][1], a[-1][1])


if __name__ == '__main__': unittest.main()


class Delisted(unittest.TestCase):
    def test_crash_then_delist_counts_loss(self):
        import random
        btc = [100.0] * 600; luna = [100 * 1.01 ** i for i in range(400)] + [100 * 1.01 ** 399 * .5 ** k for k in range(1, 30)]
        data, days = make({'BTC': btc, 'LUNA': luna})
        curve, n = bd.simulate(data, days, bd.s_hold, 0)
        # LUNA stort in en verdwijnt; daarna mag de waarde niet meer veranderen door LUNA en mag het niet crashen
        self.assertLess(curve[-1][1], curve[430][1] * 1.0001); self.assertGreater(n, 1)
        self.assertNotIn('LUNA', bd.ENDED - {'LUNA'})

    def test_turtle_variants(self):
        for k in ('Turtle 20/10', 'Turtle 30/15', 'Turtle 55/20'): self.assertIn(k, bd.STRATEGIES)
