"""Black-box launcher tests: the runtime is a local recording script, never the game."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "examples" / "Launch-LARP-NoMesh.ps1"
PS = shutil.which("powershell.exe") or shutil.which("pwsh")
RECORDER = """$args | ConvertTo-Json -Compress | Set-Content -LiteralPath $env:RECORDER -Encoding UTF8
Write-Output 'synthetic runtime only'
exit 0
"""


@unittest.skipUnless(PS, "requires Windows PowerShell or pwsh")
class Launcher(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.install = self.root / "runner"
        self.install.mkdir()
        self.game = self.root / "game folder" / "game_scarlett_master.exe"
        self.game.parent.mkdir()
        self.game.write_bytes(b"synthetic path fixture - never executed")
        self.recorder = self.root / "arguments.json"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("LARP_")}
        self.env["RECORDER"] = str(self.recorder)

    def invoke(self, *, extra=(), saved=None, expect=True, rename=False):
        if rename:
            target = self.root / "runner [release]"
            self.install.rename(target)
            self.install = target
        runtime = self.install / "record-only.ps1"
        launcher = self.install / "Launch-LARP-NoMesh.ps1"
        shutil.copyfile(SOURCE, launcher)
        runtime.write_text(RECORDER, encoding="utf-8-sig")
        if saved is not None:
            defaults = {"gameExe": str(self.game), **saved}
            (self.install / "vodka-nomesh-config.json").write_text(json.dumps(defaults), encoding="utf-8-sig")
        result = subprocess.run(
            [PS, "-NoProfile", "-NonInteractive", "-File", str(launcher), "-LarpExe", str(runtime), *extra],
            cwd=self.root, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20)
        output = result.stdout.decode("utf-8", errors="replace")
        if expect:
            self.assertEqual(result.returncode, 0, output)
            return json.loads(self.recorder.read_text(encoding="utf-8-sig"))
        self.assertNotEqual(result.returncode, 0, output)
        self.assertFalse(self.recorder.exists())
        return output

    def test_saved_console_and_budget(self):
        self.assertEqual(self.invoke(saved={"console":"series-x","streamBudget":1700}),
                         ["run","--execute","--console","series-x","--stream-budget","1700",str(self.game)])
    def test_auto_and_explicit_console_override_old_profile(self):
        self.assertEqual(self.invoke(saved={"console":"series-x","streamBudget":1700}, extra=("-StreamBudget","0","-Console","series-s")),
                         ["run","--execute","--console","series-s",str(self.game)])
    def test_bad_saved_budget_keeps_auto(self):
        self.assertEqual(self.invoke(saved={"streamBudget":"not a number"})[-2:], ["series-s",str(self.game)])
    def test_saved_brackets_and_install(self):
        new = self.root/"game [abc]"
        self.game.parent.rename(new)
        self.game = new/self.game.name
        self.assertEqual(self.invoke(saved={},rename=True)[-1],str(self.game))
        self.assertTrue(any((self.install/"logs").glob("*.log")))
    def test_missing_explicit_file_does_not_prompt_or_substitute_saved_game(self):
        out = self.invoke(saved={},extra=("-GameExe",str(self.root/"missing.exe")),expect=False)
        self.assertIn("explicit path",out)
    def test_reconfigure_persists_supplied_options(self):
        self.invoke(extra=("-Reconfigure","-GameExe",str(self.game),"-Console","series-x","-ShadowMode","0","-StreamBudget","0"))
        config=json.loads((self.install/"vodka-nomesh-config.json").read_text(encoding="utf-8-sig"))
        self.assertEqual((config["gameExe"],config["console"],config["streamBudget"]),(str(self.game),"series-x",0))
    def test_preserves_nonzero_runtime_exit(self):
        # The sibling file is a synthetic PowerShell process; no game code runs.
        launcher = self.install/"Launch-LARP-NoMesh.ps1"
        runtime = self.install/"fails.ps1"
        shutil.copyfile(SOURCE,launcher)
        runtime.write_text("Write-Output 'failure fixture'\nexit 23\n", encoding="utf-8-sig")
        result = subprocess.run([PS,"-NoProfile","-NonInteractive","-File",str(launcher),"-GameExe",str(self.game),"-LarpExe",str(runtime)],cwd=self.root,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=20)
        self.assertEqual(result.returncode,23,result.stdout)
        self.assertEqual(len(list((self.install/"logs").glob("*.log"))),1)


if __name__ == "__main__":
    unittest.main()
