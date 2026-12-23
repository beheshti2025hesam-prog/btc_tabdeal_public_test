import unittest

from configure_android_release_signing import configure_gradle


class AndroidReleaseSigningConfigTests(unittest.TestCase):
    def setUp(self):
        self.gradle = """import java.util.Properties

plugins {
    id("com.android.application")
}

android {
    compileSdk = 37
    namespace = "com.hes.tradeagent"
    buildTypes {
        getByName("debug") {
            isDebuggable = true
        }
        getByName("release") {
            optimization {
                enable = true
            }
            proguardFiles("proguard-rules.pro")
        }
    }
}
"""

    def test_injects_signing_into_existing_release_build_type(self):
        configured = configure_gradle(self.gradle)
        self.assertIn('create("release")', configured)
        self.assertIn('keyAlias = keystoreProperties["keyAlias"] as String', configured)
        self.assertIn('signingConfig = signingConfigs.getByName("release")', configured)
        self.assertEqual(configured.count('getByName("release") {'), 1)
        self.assertLess(
            configured.index('signingConfig = signingConfigs.getByName("release")'),
            configured.index("optimization {"),
        )

    def test_is_idempotent(self):
        once = configure_gradle(self.gradle)
        twice = configure_gradle(once)
        self.assertEqual(once, twice)

    def test_refuses_unrecognized_gradle_template(self):
        with self.assertRaises(ValueError):
            configure_gradle("plugins { }\nandroid { }\n")


if __name__ == "__main__":
    unittest.main()
