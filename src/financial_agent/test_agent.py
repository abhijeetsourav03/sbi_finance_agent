import unittest
from agent import Runtime, synthetic, classify, Memory
class Tests(unittest.TestCase):
    def setUp(self): self.r=Runtime(classify(synthetic(),[]))
    def test_total(self): self.assertEqual(self.r.run('total(df,"credit_paise")')['amount_paise'],5080000)
    def test_period(self): self.assertEqual(self.r.run('total(period(df,"2026-10-01","2026-11-01"),"debit_paise")')['amount_paise'],200000)
    def test_rule(self):
        r=Runtime(classify(synthetic(),[dict(contains='SALARY',direction='credit',category='Salary',treatment='income')]))
        self.assertEqual(r.run('total(equal(df,"treatment","income"),"credit_paise")')['amount_paise'],5000000)
    def test_reject(self):
        for c in ['df.to_csv("x")','__import__("os")','total(df,"balance_paise")','[x for x in df]']:
            with self.assertRaises(ValueError): self.r.run(c)
    def test_memory(self):
        m=Memory(':memory:'); m.add('rule',{'a':1}); self.assertEqual(m.get('rule'),[{'a':1}])
if __name__=='__main__': unittest.main()
