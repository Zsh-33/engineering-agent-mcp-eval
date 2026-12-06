import json
import tempfile
import unittest
from pathlib import Path

from engineering.calculator import calculate
from engineering.data_pipeline import load_raw, build_cases, parse_quantity
from engineering.judge import judge, json_answer
from engineering.specs import lookup
from engineering.report import paired


class DataTests(unittest.TestCase):
    def test_data_size_disjoint_devices(self):
        rows = build_cases(load_raw())
        self.assertEqual(len(rows), 48)
        dev = [r for r in rows if r["split"] == "dev"]
        test = [r for r in rows if r["split"] == "test"]
        self.assertEqual((len(dev), len(test)), (12, 36))
        self.assertTrue({r["part"] for r in dev}.isdisjoint({r["part"] for r in test}))

    def test_parser_rejects_broken_units(self):
        for s in ["-1 V", "2 A", "0 V", "NaN V"]:
            with self.assertRaises(ValueError):
                parse_quantity(s, "V")

    def test_lookup_and_refusal(self):
        good = lookup("tps7a02", "vin_max_v")
        self.assertEqual(good["value"], 6)
        self.assertEqual(good["source"], "https://www.ti.com/product/TPS7A02")
        self.assertEqual(lookup("TPS7A02", "junction_temperature_max_c")["status"], "insufficient")
        self.assertEqual(lookup("UNKNOWN", "vin_max_v")["status"], "not_found")

    def test_current_conversion_and_small_values(self):
        self.assertEqual(calculate("convert_current", 0.2, from_unit="A", to_unit="mA")["value"], 200)
        self.assertEqual(calculate("convert_current", 0.000025, from_unit="mA", to_unit="µA")["value"], 0.025)
        self.assertEqual(calculate("subtract", 6, 1.5)["value"], 4.5)
        self.assertEqual(calculate("convert_current", 3, from_unit="V", to_unit="A")["status"], "error")
        self.assertEqual(calculate("subtract", float("inf"), 1)["status"], "error")


class JudgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = next(c for c in build_cases(load_raw()) if c["id"] == "TPS7A02-IOUT_MA")

    def make_trace(self):
        return [
            {"name":"lookup_spec","args":{"part":"TPS7A02","field":"iout_max_a"},"requested_at":1,"completed_at":2,
             "result":lookup("TPS7A02","iout_max_a")},
            {"name":"compute_number","args":{"operation":"convert_current","a":0.2,"from_unit":"A","to_unit":"mA"},
             "requested_at":3,"completed_at":4,"result":calculate("convert_current",0.2,from_unit="A",to_unit="mA")}]

    def answer(self, **kwargs):
        obj={"status":"ok","value":200,"unit":"mA","source":self.case["expected"]["source"],"explanation":"lookup then convert"}
        obj.update(kwargs)
        return json.dumps(obj)

    def test_valid_trace_passes(self):
        self.assertTrue(judge(self.case,self.answer(),self.make_trace())["strict_success"])

    def test_guessing_not_pass(self):
        # Correct final answer is inadequate without successful, ordered tool use.
        self.assertFalse(judge(self.case,self.answer(),[])["strict_success"])
        t=self.make_trace();t[1]["requested_at"]=1
        self.assertFalse(judge(self.case,self.answer(),t)["tool_path_ok"])
        t=self.make_trace();t[1]["args"]["a"]=0.3
        self.assertFalse(judge(self.case,self.answer(),t)["tool_path_ok"])

    def test_wrong_source_unit_and_format(self):
        for ans in [self.answer(unit="A"), self.answer(source="https://example.com"),
                    self.answer(value="200"), "not JSON", self.answer(value=float("nan"))]:
            self.assertFalse(judge(self.case,ans,self.make_trace())["strict_success"])

    def test_paired_counts(self):
        rows=[]
        for i,(a,b) in enumerate([(True,True),(True,False),(False,True),(False,True),(False,False)]):
            for p,v in [("baseline",a),("optimized",b)]:
                rows.append({"case_id":str(i),"prompt":p,"error":None,"scores":{"strict_success":v}})
        out=paired(rows,5)
        self.assertEqual((out["both_pass"],out["baseline_only"],out["optimized_only"],out["neither"]),(1,1,2,1))
        self.assertEqual(out["strict_success_difference"],.2)


if __name__ == "__main__":
    unittest.main()
