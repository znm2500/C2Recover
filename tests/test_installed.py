import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from addons import parse_addon, variant

class InstalledTests(unittest.TestCase):
    source="""function GetPluginSettings(){return {"id":"Demo"};}
    var act_id=1;
    AddNumberParam("x"); AddAction(act_id++,0,"A","a","a","a","Set");
    AddObjectParam("obj"); AddAction(act_id++,0,"B","b","b","b","Set");"""

    def test_overloads(self):
        spec=parse_addon(self.source)[2]
        self.assertEqual(variant(spec,'acts','Set',(0,))[0],1)
        self.assertEqual(variant(spec,'acts','Set',(4,))[0],2)
        with self.assertRaises(ValueError):
            variant(spec,'acts','Set',(3,))

    def test_indistinguishable(self):
        spec=parse_addon(self.source.replace('ObjectParam','NumberParam'))[2]
        with self.assertRaises(ValueError):
            variant(spec,'acts','Set',(0,))

    def test_duplicate_id(self):
        with self.assertRaises(ValueError):
            parse_addon(self.source.replace('act_id++','1'))
