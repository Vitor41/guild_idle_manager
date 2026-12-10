from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PromoteStableReleaseWorkflowTests(unittest.TestCase):
    def setUp(self):
        workflow = ROOT / ".github" / "workflows" / "promote-stable-release.yml"
        self.prepare, self.publish = workflow.read_text(encoding="utf-8").split("\n  publish:\n", 1)

    def test_exact_dev_commit_and_verified_assets_precede_build(self):
        checks = (
            "if ($commit -cne $env:APPROVED_COMMIT)",
            "git merge-base --is-ancestor $commit HEAD",
            "git checkout --detach $commit",
            "--channel DEV --version $env:VERSION",
            "-Channel stable -GitHubPublicKeyBase64 $env:PRD_PUBLIC_KEY",
        )
        positions = [self.prepare.index(check) for check in checks]
        self.assertEqual(positions, sorted(positions))

    def test_prd_trust_key_and_update_floor_are_bound_to_the_stable_assets(self):
        self.assertIn("[Convert]::ToHexString($prdKey) -ceq [Convert]::ToHexString($devKey)", self.prepare)
        self.assertIn("secrets.GIM_PRD_PRIVATE_KEY_B64", self.prepare)
        self.assertNotIn("secrets.GIM_RELEASE_PRIVATE_KEY_B64", self.prepare)
        self.assertEqual(self.prepare.count("--minimum-supported-version 1.0.1"), 2)
        self.assertIn("GuildIdleManager-stable-Setup.exe", self.prepare)

    def test_prd_installer_embeds_the_executor_and_fingerprint_of_the_built_tree(self):
        required = (
            "fingerprint_tree(Path(sys.argv[1]))",
            "--onefile --name GimStableSwap",
            "app/desktop/stable_swap_cli.py",
            '"/DPayloadDir=$payload"',
            '"/DStableSwapExecutor=$executor"',
            '"/DStableSwapFingerprint=$fingerprint"',
            '"/DStableRuntimeInventory=$inventory"',
        )
        for snippet in required:
            with self.subTest(snippet=snippet):
                self.assertIn(snippet, self.prepare)

    def test_only_explicit_protected_job_can_publish(self):
        self.assertIn("default: false", self.prepare)
        self.assertIn("contents: read", self.prepare)
        self.assertNotIn("gh release create", self.prepare)
        self.assertIn("needs: prepare", self.publish)
        self.assertIn("if: inputs.publish", self.publish)
        self.assertIn("environment: release-publish-prd", self.publish)
        self.assertIn("git/ref/tags/$tag", self.publish)
        self.assertIn("$stableRef.object.sha -cne $env:COMMIT", self.publish)
        self.assertNotIn("--method POST", self.publish)
        self.assertIn("--verify-tag", self.publish)
        self.assertNotIn("--prerelease", self.publish)
