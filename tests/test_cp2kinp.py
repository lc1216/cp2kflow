"""CP2K 输入结构化引擎回归：往返无损 + 段/关键字编辑语义。"""

import unittest

from core import cp2kinp

from helpers import read, workdir, write

SAMPLE = """&GLOBAL
  PROJECT cp2k
  RUN_TYPE CELL_OPT
&END GLOBAL

# 注释必须原样保留
&FORCE_EVAL
  METHOD Quickstep
  STRESS_TENSOR ANALYTICAL
  &DFT
    CHARGE        0
    MULTIPLICITY  6
    UKS  .TRUE.
    &SCF
      EPS_SCF 1.0E-5
      MAX_SCF 500
      &OT ON
        MINIMIZER DIIS
      &END OT
    &END SCF
    &KPOINTS
      SCHEME MONKHORST-PACK 3 3 3
    &END KPOINTS
  &END DFT
  &SUBSYS
    &CELL
      A 5.0 0.0 0.0
    &END CELL
    &COORD
      Fe       0.00000000       0.00000000       0.00000000
      Cl       1.00000000       0.00000000       0.00000000
    &END COORD
    &KIND Fe
      BASIS_SET DZVP-MOLOPT-PBE-GTH-q16
      POTENTIAL GTH-PBE-q16
    &END KIND
  &END SUBSYS
&END FORCE_EVAL
&MOTION
  &CELL_OPT
    MAX_ITER 200
  &END CELL_OPT
&END MOTION
"""

NO_TRAILING_NEWLINE = "&GLOBAL\n  PROJECT cp2k\n&END GLOBAL"


class RoundTripTests(unittest.TestCase):
    def test_dump_is_byte_identical(self):
        doc = cp2kinp.parse(SAMPLE)

        self.assertEqual(doc.dump(), SAMPLE)

    def test_trailing_newline_is_preserved(self):
        self.assertEqual(cp2kinp.parse(NO_TRAILING_NEWLINE).dump(), NO_TRAILING_NEWLINE)

    def test_crlf_is_preserved(self):
        text = SAMPLE.replace("\n", "\r\n")

        self.assertEqual(cp2kinp.parse(text).dump(), text)

    def test_file_round_trip(self):
        with workdir("cp2kinp-roundtrip"):
            write("in.inp", SAMPLE)
            doc = cp2kinp.load("in.inp")
            cp2kinp.save(doc, "out.inp")

            self.assertEqual(read("out.inp"), SAMPLE)


class StructureTests(unittest.TestCase):
    def setUp(self):
        self.doc = cp2kinp.parse(SAMPLE)

    def test_find_by_path(self):
        self.assertIsNotNone(self.doc.find("FORCE_EVAL"))
        self.assertIsNotNone(self.doc.find("force_eval/dft/scf/ot"))     # 路径大小写无关
        self.assertIsNone(self.doc.find("FORCE_EVAL/NOPE"))

    def test_require_raises_with_path(self):
        with self.assertRaises(cp2kinp.InpParseError) as ctx:
            self.doc.require("FORCE_EVAL/NOPE")

        self.assertIn("FORCE_EVAL/NOPE", str(ctx.exception))

    def test_find_all_replicas(self):
        doc = cp2kinp.parse("&BAND\n  &REPLICA\n    COORD_FILE_NAME a.xyz\n  &END REPLICA\n"
                            "  &REPLICA\n    COORD_FILE_NAME b.xyz\n  &END REPLICA\n&END BAND\n")

        self.assertEqual(len(doc.find_all("BAND/REPLICA")), 2)

    def test_iter_sections_by_name(self):
        names = [s.get("BASIS_SET") for s in self.doc.iter_sections("KIND")]

        self.assertEqual(names, ["DZVP-MOLOPT-PBE-GTH-q16"])

    def test_missing_end_raises(self):
        with self.assertRaises(cp2kinp.InpParseError) as ctx:
            cp2kinp.parse("&MOTION\n  &CELL_OPT\n    MAX_ITER 200\n")

        message = str(ctx.exception)
        self.assertIn("缺少 &END", message)
        self.assertIn("&CELL_OPT", message)

    def test_stray_end_raises(self):
        with self.assertRaises(cp2kinp.InpParseError):
            cp2kinp.parse("&GLOBAL\n&END GLOBAL\n&END MOTION\n")


class KeywordTests(unittest.TestCase):
    def setUp(self):
        self.doc = cp2kinp.parse(SAMPLE)

    def test_get(self):
        dft = self.doc.find("FORCE_EVAL/DFT")

        self.assertEqual(dft.get("CHARGE"), "0")
        self.assertEqual(dft.get("MULTIPLICITY"), "6")
        self.assertIsNone(dft.get("NOPE"))

    def test_set_keeps_indent_and_separator(self):
        dft = self.doc.find("FORCE_EVAL/DFT")
        dft.set("CHARGE", 3)

        self.assertIn("    CHARGE        3\n", self.doc.dump())

    def test_set_path(self):
        self.doc.set_path("GLOBAL/RUN_TYPE", "MD")

        self.assertIn("  RUN_TYPE MD\n", self.doc.dump())
        self.assertNotIn("CELL_OPT\n&END GLOBAL", self.doc.dump())

    def test_set_missing_key_appends_inside_section(self):
        dft = self.doc.find("FORCE_EVAL/DFT")
        dft.set("CHARGE", 1)
        dft.set("WFN_RESTART_FILE_NAME", "x.wfn")

        text = self.doc.dump()
        self.assertIn("WFN_RESTART_FILE_NAME x.wfn\n", text)
        # 新行应落在 &DFT 内、&END DFT 之前
        self.assertLess(text.index("WFN_RESTART_FILE_NAME"),
                        text.index("&END DFT"))

    def test_drop_key_and_section(self):
        doc = cp2kinp.parse(SAMPLE)

        self.assertEqual(doc.drop_path("FORCE_EVAL/DFT/KPOINTS"), 1)
        self.assertIsNone(doc.find("FORCE_EVAL/DFT/KPOINTS"))
        self.assertNotIn("MONKHORST-PACK", doc.dump())

        dft = doc.find("FORCE_EVAL/DFT")
        self.assertEqual(dft.drop("UKS"), 1)
        self.assertIsNone(dft.get("UKS"))

    def test_drop_children_keep(self):
        doc = cp2kinp.parse(SAMPLE)
        motion = doc.find("MOTION")
        removed = motion.drop_children(keep=("CONSTRAINT",))

        self.assertEqual(removed, ["CELL_OPT"])

    def test_rename_section(self):
        doc = cp2kinp.parse(SAMPLE)
        doc.rename_path("MOTION/CELL_OPT", "GEO_OPT")

        text = doc.dump()
        self.assertIn("&GEO_OPT\n", text)
        self.assertIn("&END GEO_OPT\n", text)
        self.assertNotIn("&CELL_OPT", text)          # RUN_TYPE CELL_OPT 关键字不受影响

    def test_ensure_creates_nested_sections(self):
        doc = cp2kinp.parse("&GLOBAL\n&END GLOBAL\n")
        sec = doc.ensure("MOTION/MD/THERMOSTAT")
        sec.set("TYPE", "CSVR")

        text = doc.dump()
        self.assertIn("&MOTION\n", text)
        self.assertIn("  &MD\n", text)
        self.assertIn("    &THERMOSTAT\n", text)
        self.assertIn("&END THERMOSTAT\n", text)

    def test_ensure_reuses_existing(self):
        doc = cp2kinp.parse(SAMPLE)

        self.assertIs(doc.ensure("FORCE_EVAL/DFT"), doc.find("FORCE_EVAL/DFT"))

    def test_section_level_ensure(self):
        doc = cp2kinp.parse(SAMPLE)
        subsys = doc.require("FORCE_EVAL/SUBSYS")

        cell = subsys.ensure("CELL")
        subsys.ensure("CELL").set("PERIODIC", "XYZ")

        self.assertIs(cell, subsys.first("CELL"))
        self.assertIn("PERIODIC XYZ", doc.dump())

    def test_append_section_with_body(self):
        doc = cp2kinp.parse("&MOTION\n&END MOTION\n")
        motion = doc.require("MOTION")
        motion.append_section("PRINT", lines=["    &RESTART\n", "      BACKUP_COPIES 1\n",
                                              "    &END RESTART\n"])

        text = doc.dump()
        self.assertIn("  &PRINT\n", text)
        self.assertIn("      BACKUP_COPIES 1\n", text)

    def test_section_arg(self):
        kinds = self.doc.iter_sections("KIND")

        self.assertEqual([k.arg for k in kinds], ["Fe"])
        self.assertEqual(self.doc.require("MOTION/CELL_OPT").arg, "")
        self.assertEqual(cp2kinp.parse("&PRINT\n&END PRINT\n").require("PRINT").arg, "")

    def test_drop_sections_across_tree(self):
        doc = cp2kinp.parse("&A\n  &PRINT\n  &END PRINT\n  &B\n    &PRINT\n    &END PRINT\n  &END B\n&END A\n")

        self.assertEqual(doc.drop_sections("PRINT"), 2)
        self.assertIsNone(doc.find_deep("PRINT"))

    def test_find_deep_ignores_level(self):
        mgrid = self.doc.find_deep("MGRID")

        self.assertIsNone(mgrid)                      # SAMPLE 里没有 MGRID
        self.assertIsNotNone(cp2kinp.parse("&A\n &B\n  &C\n  &END C\n &END B\n&END A\n").find_deep("C"))

    def test_replace_body_keeps_sections_when_asked(self):
        doc = cp2kinp.parse(SAMPLE)
        scf = doc.find("FORCE_EVAL/DFT/SCF")
        scf.replace_body(["      EPS_SCF 1.0E-7\n", "      MAX_SCF 200\n"], keep_sections=True)

        text = doc.dump()
        self.assertIn("EPS_SCF 1.0E-7", text)
        self.assertNotIn("EPS_SCF 1.0E-5", text)
        self.assertIn("&OT ON", text)          # 子段被保留

    def test_replace_body_drops_sections_by_default(self):
        doc = cp2kinp.parse(SAMPLE)
        doc.find("FORCE_EVAL/DFT/SCF").replace_body(["      EPS_SCF 1.0E-9\n"])

        self.assertNotIn("&OT ON", doc.dump())

    def test_replace_coord_body(self):
        doc = cp2kinp.parse(SAMPLE)
        coord = doc.find("FORCE_EVAL/SUBSYS/COORD")
        coord.replace_body(["      Fe  0.1 0.2 0.3\n"])

        text = doc.dump()
        self.assertIn("      Fe  0.1 0.2 0.3\n", text)
        self.assertNotIn("Cl       1.00000000", text)
        self.assertIn("&KIND Fe", text)        # 兄弟段不受影响


if __name__ == "__main__":
    unittest.main()
