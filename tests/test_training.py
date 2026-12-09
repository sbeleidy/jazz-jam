import unittest

from jazz_retico.training import (
    TrainConfig,
    run_overfitting_benchmark,
)


class TestMultiSkillRoleTraining(unittest.TestCase):
    def test_benchmark_compares_three_regimes_and_measures_ood_generalization(self):
        cfg = TrainConfig(episodes=36, bars_per_episode=6, eval_episodes=8, seed=42)
        results = run_overfitting_benchmark(cfg)

        self.assertIn("regimes", results)
        for name in ("fixed_role", "monolithic_shared", "shared_trunk_role_heads"):
            self.assertIn(name, results["regimes"])
            regime = results["regimes"][name]
            self.assertEqual(len(regime["train_curve"]), cfg.episodes)
            self.assertIn("in_dist_eval", regime)
            self.assertIn("ood_sitin_eval", regime)
            self.assertIn("generalization_gap", regime)
            # Bass hard-invariant firewall holds 100% across all regimes
            self.assertEqual(regime["ood_sitin_eval"]["hard_violations"], 0)

        fixed = results["regimes"]["fixed_role"]
        shared_heads = results["regimes"]["shared_trunk_role_heads"]

        # Multi-skill shared-trunk + role-heads should beat fixed-role on OOD sit-in jams
        self.assertGreater(
            shared_heads["ood_sitin_eval"]["composite_score"],
            fixed["ood_sitin_eval"]["composite_score"],
        )
        self.assertGreaterEqual(
            shared_heads["ood_sitin_eval"]["forward_recovery_rate"],
            fixed["ood_sitin_eval"]["forward_recovery_rate"],
        )

    def test_shared_trunk_beats_monolithic_average_on_role_specialization(self):
        cfg = TrainConfig(episodes=36, bars_per_episode=6, eval_episodes=8, seed=7)
        results = run_overfitting_benchmark(cfg)

        mono = results["regimes"]["monolithic_shared"]
        shared_heads = results["regimes"]["shared_trunk_role_heads"]

        # Shared-trunk + role-heads preserves sharper role differentiation than monolithic averaging
        self.assertGreater(
            shared_heads["ood_sitin_eval"]["composite_score"],
            mono["ood_sitin_eval"]["composite_score"],
        )


if __name__ == "__main__":
    unittest.main()
