"""Reviewed full-lane report inventory and private report validation."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree

# Preserve the complete 0ae625c inventory and add cad3d91 Wave 3 coverage.
REPORT_COUNTS = {
    "ordinary-db-core": {
        "f01": 85,
        "d08": 322,
        "w3_receipt_boundary": 4,
        "w3_checkin": 8,
        "w3_checkin_races": 12,
        "w3_intake": 10,
        "w3_intake_races": 15,
        "w3_admission_controls": 2,
        "w3_admission_confirmations": 9,
        "w3_admission": 20,
        "w3_admission_races": 20,
        "w3_discovery_authorization": 2,
        "w3_queue_policy": 11,
        "w3_placement_races": 4,
        "w4_db_security": 2,
        "w4_db_lock_order": 12,
        "w4_metrics": 3,
    },
    "ordinary-db-clinical": {
        "w3_boundary_security": 4,
        "w3_queue_scope": 3,
        "w3_visits": 12,
        "w3_visit_races": 10,
        "w3_cancel_replace": 6,
        "w3_cancel_replace_races": 14,
        "w3_reschedule": 17,
        "w3_reschedule_races": 30,
        "w3_bulk": 20,
        "w3_bulk_races": 21,
        "w3_reconciliation": 10,
        "w3_day_review": 6,
        "w3_cutoff_races": 10,
        "w3_migration": 1,
        "w3_operation_boundaries": 4,
        "w4_preflight_cleanup": 10,
        "w4_backend_interactions": 15,
        "w4_backend_security": 6,
        "w4_staff_acceptance": 7,
        "w4_file_persistence": 6,
        "w4_file_migration": 2,
        "w4_file_races": 31,
        "w4_exports": 13,
        "w4_export_races": 49,
        "w4_notifications": 12,
        "w4_notification_races": 16,
        "w4_worker_races": 7,
        "w4_db_migrations": 5,
        "w4_db_invariants": 8,
        "w4_push_persistence": 21,
    },
    "ordinary-stack": {
        "d06": 19,
        "b06": 62,
        "b07": 71,
        "b08": 34,
        "b09": 80,
        "b10": 143,
        "d11": 4,
        "b05-backend": 44,
        "topology-seed": 3,
        "topology-verify": 3,
        "secrets": 41,
        "health-1": 3,
        **{f"health-{i}": 1 for i in range(2, 9)},
        "auth-mail": 19,
        "sessions": 60,
        "b05-invited": 2,
        "w3_bff": 4,
        "w3_visit_bff": 2,
        "w3_cancel_replace_bff": 1,
        "w3_reschedule_bff": 1,
        "w3_reconciliation_bff": 3,
        "w4_files_bff": 8,
        "w4_files_transport_loss": 1,
        "w4_files_scanner_outage": 1,
        "w4_files_policy_mismatch": 1,
        "w4_exports_bff": 3,
        "w4_contracts_bff": 6,
        "w4_events_bff": 4,
        "w4_events_backpressure": 7,
        "w4_events_reset": 1,
        "w4_push": 3,
        "w4_metrics_bff": 3,
        "w4_metrics_missing_bound": 1,
        "w4_worker_compose": 1,
        "w4_worker": 4,
        "web-ingress": 3,
        "sender": 4,
        "recovery": 27,
        "owner-invite": 1,
        "wave5-us1": 1,
        "wave5-us2": 1,
        "wave5-us3": 1,
        "wave5-us4": 1,
        "wave5-us5": 1,
        "wave5-us6": 1,
        "web-adapter": 6,
        "sender-mail-down": 1,
    },
    "historical": {"historical": 163},
    "compat": {
        "compat-us1": 25,
        "compat-us1-source-web-runtime": 1,
        "compat-us2": 8,
        "compat-us3": 10,
        "compat-us1-web": 9,
        "compat-us1-source-web": 2,
    },
}
TAP_REPORTS = {"web-ingress", "web-adapter", "compat-us1-web", "compat-us1-source-web"}

# JUnit case identity hashes from independent collection of the reviewed
# selectors, with the exact locked pytest 9.1.1.
EXPECTED_IDENTITY_DIGESTS = {
    "f01": "17980c364304ae72a04689a7977122bfa3b90f089994a9ab1aa8c0aa593a9d89",
    "d08": "a7b9477b4f6bb81507290169ec7e2618063dff8d3f4d80999f4443151c022ac6",
    "w3_receipt_boundary": "0171f5704c5e9a20f845a87cb45e1ad8eaf9bf31bf359ac59e8443081cb31e55",
    "w3_checkin": "10b214226e9521ae532073188db385528ce75c4ce38b6e4387fe7265a03012c4",
    "w3_checkin_races": "76ed0602d24668ba8207e3b24800c2f4ecd02cf1c48c460ed616d0bca79b885e",
    "w3_queue_scope": "03e53d783fa21d47c7e155665d2c8d3664153485b327ed08ad585ba0f1e9cae2",
    "w3_intake": "96dc4149fe3a6b2f6a1d476ec97f06247d0f858df009d2ecc51edd11489e9ea5",
    "w3_intake_races": "9d703696fa9cfba8c819012adaa707beb320dc5d83f4f9f40ac48374c31f23d4",
    "w3_admission_controls": "abe4eec7001932965ff19997cfdbe5a961cee8d7e38433d3d101146ee4c49a16",
    "w3_admission_confirmations": "86e899ac3468195798a787547927d229af75498b8936bf2acb4fd8a9dd647965",
    "w3_discovery_authorization": "8b439da5621478a793e9345eaf92ce7ca133a21da7da955fc3b2987b8e48faa3",
    "w3_admission": "88a2f2163430ca67b938702b52ac35d65419a9046e7b479c33b75a74e42f2285",
    "w3_admission_races": "09ef4bfb2e5ab3dfced0431da6ca23a3f6ee85808a20dd895ee746d107af8c73",
    "w3_queue_policy": "fcbc287905c6452d4274d070005936d4c0aa25ef710159e98651ea38d6b89cc8",
    "w3_placement_races": "71f9757994c5f8808a2eac03fe2da6379db27056a6fb37c23caea82e03bc00c7",
    "w3_visits": "79c552cbe7f5c3cb5971f49c69ffbcb83042a0cb072fbd661aabf5dc36ee8db0",
    "w3_visit_races": "6f09ea079c876da6f385b5b04fd3996e7a5e23f78c9c09b817ff0b40b66604c9",
    "w3_bff": "0ea0322495a3166b71ef64b2cc230f1122029b5e6e202a6d031050aebc10ff99",
    "w3_visit_bff": "7808a3789224fe62a633e8b98ca0925763bbbcb27ed53077d924b09bb19e7f5c",
    "w3_cancel_replace": "1b6c247be8fb8953bae11610385234cea2bdce1b4cf6ea03e7206a27fe15b049",
    "w3_cancel_replace_races": "efe572d10dc05240e353c4ad9974b47668df6def6f30347275eb6ab772ce1787",
    "w3_cancel_replace_bff": "5e2fe9e5d46f94bb7db57e8a9f6b3f10c263e38061eb6be4e1a6dd0c057dece4",
    "w3_reschedule": "a30d3eed80eee7a84a556980d5b6a8169c55d2fad44be46c488a1ae42cc73388",
    "w3_reschedule_races": "58e0668e230ee158a6fd15fd26c25c531593c31a0ecd74d12f6a87fcdbff7a6c",
    "w3_reschedule_bff": "c7da0299cff01f24b39de01cb243111efe52cd41ca0419b1a2569267f4cd50a9",
    "w3_bulk": "082d9f8e1510cdb86d267261dc7fe2715937c6d9d2935ddb2fa6fd6cd473d109",
    "w3_bulk_races": "aff26bddc084d6adfa259e3fed9d5cd1e0d49a60c21cd881ede9ee4cb46abe91",
    "w3_reconciliation": "e932d4e144e5164fdf65d7586a165f7e481250fd653a53a2460e72020d968a66",
    "w3_day_review": "871240b2097befa110329e728428b1a666e2fbbe040275c317c909348c5bde13",
    "w3_cutoff_races": "747e2c144c81a128972834afafa81a1b594c9139f0715f78810704a1f6afb772",
    "w3_migration": "68613650895a7c2b16cdf73642888fde1a9a0d51cf74fa433bb3a3d10f7c81bb",
    "w3_operation_boundaries": "9b8d776a906a3ea52355725aecf1d138b2a74223fd66babc6ae01b97942f89f5",
    "w3_boundary_security": "466d49747c1f0958b534c5182cfbe60f6fc196af064d3fa238ad68fc8d098d55",
    "w4_file_persistence": "b4995a39a834d26b416f3a896261d17bceb2d6d439ef5fcc2047704d33023c44",
    "w4_file_migration": "de7c22e939d93f0336b5ba35cb9767647e9237ed99711a70bad45f8b5df28e60",
    "w4_file_races": "8f83fe2b7684a328d02cece2895c1b16464fcff6da6f8402c0d9d94687b5d4fe",
    "w4_exports": "b89f4a4112aee2f1629119a4886c66b3d67fd251af736cca3bbf32cf97cc2213",
    "w4_export_races": "e897f146a8b228dcd29dc05d65d3f56dfe5c3ace5f7677cfab8e14b15dd88d4f",
    "w4_exports_bff": "6fce93b86a9a99fa766a36d561c6d126cb58d37edc0a0d27a719af6168265530",
    "w4_notifications": "2e44217409db6f22a69c6c4297c3ce9486194cb0695c43c87f2a6e72b8bf1cc9",
    "w4_notification_races": "4b5eeeed3234d047523f04629aa79c612096c90677fda93a1faa3c4235d4144e",
    "w4_worker_races": "fcc496e5ae47d2715ea6f26611fbd6a830ce2139b56de27752b6112ebe6b2e98",
    "w4_db_security": "c361bcea590701886cb2411cd032b93a3af44ac475f970cf45f2bff763c4f5e0",
    "w4_db_migrations": "e0b3a27e053c5a59aeed3954b785d3853915fcb45bf73981a0fd9658cf20a1e4",
    "w4_db_invariants": "faf26ad7f28288d383487d8c4be47debc4b9d5b05e6b1e73dc89dc57c47a0c09",
    "w4_db_lock_order": "df3b1b2f3ec5879289342910bf44a1ce59cf2dbbbc049078f1d632b66eeab30e",
    "w4_push_persistence": "3bb532fd67e914dd0ce52ba502892891f052c816313f1a7644dea8a6b9c9e64f",
    "w4_metrics": "9c981193540c011d7b42268a16daac42100a28cd8d63c99b155f44762ebafdde",
    "w4_preflight_cleanup": "7b8d02aa15996e9e41aebf6d889b30613e1f30d6a7121b14231a67f5012bae3b",
    "w4_backend_interactions": "5f08f38e6ccef7be9bafc6430de39634a031214341e708534de5548d13145c92",
    "w4_backend_security": "7e5cf99d9e54685628064b27ede0c38feb0d9b70525f5fb3b8cbe35b9695126d",
    "w4_contracts_bff": "3171bb37132bbf5a8c4fa3e13f26cd31fd12caec23fcd6b3cd73b8f973080142",
    "w4_staff_acceptance": "ad37e5dc302ffd6ab23708fc14003e2da6bd570d2d4313206526e449cead6685",
    "w4_metrics_bff": "4f49801bffc4b4972339b909b0b2457a66c384d934c077b02e464e40b9694606",
    "w4_metrics_missing_bound": "b1899fbf39244ebdbbb953c10e58770f1056717c6040c695a9c7ced252f1f0f6",
    "w4_push": "fa47ac8f18b6fa48e3ac74208c68382ec8d2a84520494fef9ea6eebf28a2d166",
    "w4_worker_compose": "712d12c42920eb0d833c2c88adc845f5ad36b78eebb0a06d64a8475ecd5a4cae",
    "w4_worker": "263764d52f04adf14276c7c932608e2145ab3be8dc8146aefb06890588ee5de2",
    "w4_events_bff": "3f197138b60f276d4ead6c92d5fb53dbcccd04f5a3178106c708c9a5c27066fe",
    "w4_events_backpressure": "b3f68d59e3e3c8cc05e461c871803eb0243cc2b7d79f25875a1caec2069bffa7",
    "w4_events_reset": "d1ea60d0d6885b9bf49fd60cad4a81eb5a9385a81ab07695b549fa01c7a2bda4",
    "w4_files_bff": "aaa0b035741e3a25a1b6cb535e70ae19d1321f0a46eb8faf8b7ca5247cbe9854",
    "w4_files_transport_loss": "9b41aa4b0e52e662cfde662a58f549466d06fded3c988283dfa9e9418f0358c3",
    "w4_files_scanner_outage": "c72f1608932e365f0a8d94e634bb8999baecdd82c5774945fa6ee45b417fcbfc",
    "w4_files_policy_mismatch": "8ce16f8608656d8c4d021f728d9b8e373d47f782ac1d3a9431fc2b0243e3abd9",
    "w3_reconciliation_bff": "f331363b67f757be4160105d5649e56ff292a0b7128aa450302ee39816319e7c",
    "d06": "67c96d46ec3790d9b4ac545cc5255e9507d0606997e9e4205e501453a493d305",
    "b06": "f830913e453be63bde452dccc4d42503bf0efb6b1ec9ae4634999b6c7ec4446a",
    "b07": "601e8005ea67693babd6c717ee794fa7ca1d2be08ec7ccac58c2e1355127388c",
    "b08": "66d4d3872b465c860267c4d1589374bec7c9c9d4139405317e621dc4953177b9",
    "b09": "900090bc29c85f248b7230ce99b55b7acb50e5f6e1f14456245068c6c2598fbc",
    "b10": "c6e9770a8b028d00ad0472d651502c5794db422b850350a35ce194488b1ba72a",
    "d11": "c2fb29496fd2619b250027e3d7d613867f5f3c471fc40b50e06df2f59e4c0f0b",
    "b05-backend": "6c5cada866b04da2c953240dd7312e610792db8f5c6c7f8ef80fadf5dd8a6693",
    "secrets": "3da3a5aeccc920bbb284fd239d60a0d4dbffc1627f1219fe5f8ce82197031d6e",
    "auth-mail": "3dd14d0ca3055417a7a775e17a767f7531bda104929fc9f0d2adc2997206ce65",
    "sessions": "20440077b6a31f0885af672b08f02337abe51aaf098271d713cf9979f7615cc6",
    "b05-invited": "77dd6494a40affbe1071cf9f4b5e17f8ef2b5892f3da5ca93b6b9f6bdf5778de",
    "sender": "d7f8954837c55cd8b7b52a3baf27cf812f47a9e5c5c56fa50f74451ed17f51cb",
    "recovery": "240e51eb5caad7e5489c0aa97e8444f95d62d250e87f45e21587f1a3fe1498a8",
    "sender-mail-down": "e7e8709cf9fd1fb8383cac1be504ef3da9425a966a27c76f1098802eeb7b9211",
    "topology-seed": "b0763c01f485d644af976d1e22e4d687fc1c5bbb62b110305a6d761369c896fd",
    "topology-verify": "b0763c01f485d644af976d1e22e4d687fc1c5bbb62b110305a6d761369c896fd",
    "health-1": "78b7e67dfe6b91b4ea94f1dba5ee97fb2b4a8e871647794eb50d88e71b4a9321",
    **{
        f"health-{i}": "3b10006353cd901890a95acd125214cca76ad6e000489bf551686815e739b3ac"
        for i in range(2, 9)
    },
    "compat-us1": "b857e4343f002dc54a02c3e91bd0b6bba95704baf5e9c4c13f6db7dce727f81e",
    "compat-us1-source-web-runtime": "448c3768a045129047d55ee22f5d143b2d265c028d9117e47f54273051d56c63",
    "compat-us2": "5e707339d7f0327d871b123bc6f37afd8831451353c91fb001cc438c25a947de",
    "compat-us3": "45d8d3d8eb26b926d41ce51262bd602c4d9bf6efa2b57bad64fc74012163c128",
    "historical": "234544850cb48a49c92748bc42127aecda79825e30f7558745c7d137a8d0333e",
    "web-ingress": "a2e6f0da196f5a69cc347bbdab982f2b7d73cb426868feafa536815f8ecf2c94",
    "web-adapter": "076cd699ba7d1382def035d4f76f3e3cfdbe3021eb1ef0a618fa75e29524dee4",
    "compat-us1-web": "56bf3abe5e030b43996161d25ef372f6982b13175e2e3371ea7d028238124864",
    "compat-us1-source-web": "7f965a08f728299d64ec8ddea08163fba944b38f8745c22125e53e29461380a7",
    "owner-invite": "5dd15213f56ee574c6b17b372cbd34565e12cbb39278fbfcdb4b7b1ee1e573af",
    "wave5-us1": "9f989a331d422d93fe0d1f23b9c3af23bf9fe3b70c6c0527177d56d871f97db9",
    "wave5-us2": "928f53d34671d8b760fe524e3323bc1027b9f88c31611e58ac31165d588e313c",
    "wave5-us3": "d9e8459db25b021fc2219de5cba17470904ed5eb87dcf55c3c4c407b491e4d3c",
    "wave5-us4": "2a92deac6e4d26a4233d08eb72b46e96b5fc2d7b86f7b3434894f8654ec393db",
    "wave5-us5": "f38f73b493fe98eefb27928fe0ef4d4c8e400a833204e8590d8443ecaab0ffa1",
    "wave5-us6": "4922378d1c2d7c90a876ff0a0e29560d24a4984b5fdb9e7c3b1da53c81faec85",
}


def _digest(document: object) -> str:
    canonical = json.dumps(
        document, sort_keys=True, ensure_ascii=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid or incomplete mandatory report coverage")


class _ReportRejection(ValueError):
    """Carries only a source-defined rejection code, never report data."""


def _report_require(condition: bool, reason: str) -> None:
    if not condition:
        raise _ReportRejection(reason)


def _report_diagnostic(name: str, reason: str) -> None:
    # Callers supply only reviewed inventory labels and source-defined codes.
    print(f"FOUNDATION_REPORT_REJECTED report={name} reason={reason}", file=sys.stderr)


def _require_inventory(folder: Path, filenames: dict[str, str]) -> None:
    try:
        _require(
            folder.is_dir()
            and not any(path.is_symlink() for path in (folder, *folder.parents))
        )
        present = {path.name for path in folder.iterdir()}
    except OSError:
        _report_diagnostic("inventory", "INVENTORY_IO_ERROR")
        raise ValueError("invalid or incomplete mandatory report coverage") from None
    if present != set(filenames):
        for filename in sorted(filenames.keys() - present):
            _report_diagnostic(filenames[filename], "REPORT_MISSING")
        if present - set(filenames):
            _report_diagnostic("inventory", "UNEXPECTED_REPORT")
        _require(False)


def _junit_identities(path: Path, count: int) -> list[tuple[str, str]]:
    root = ElementTree.parse(path).getroot()
    _report_require(root.tag in {"testsuite", "testsuites"}, "JUNIT_ROOT_TAG")
    suites = [root] if root.tag == "testsuite" else list(root)
    _report_require(
        bool(suites) and all(suite.tag == "testsuite" for suite in suites),
        "JUNIT_SUITE_STRUCTURE",
    )
    identities = []
    for suite in suites:
        cases = suite.findall("testcase")
        try:
            declared = int(suite.get("tests", "-1"))
        except ValueError:
            raise _ReportRejection("JUNIT_TESTS_NOT_INTEGER") from None
        _report_require(declared == len(cases), "JUNIT_SUITE_TEST_COUNT")
        for field in ("errors", "failures", "skipped"):
            _report_require(suite.get(field) == "0", f"JUNIT_SUITE_{field.upper()}")
        for case in cases:
            _report_require(
                not any(
                    case.find(tag) is not None
                    for tag in ("error", "failure", "skipped")
                ),
                "JUNIT_CASE_NOT_PASSING",
            )
            classname, name = case.get("classname"), case.get("name")
            _report_require(
                bool(classname) and bool(name), "JUNIT_CASE_IDENTITY_MISSING"
            )
            identities.append((classname, name))
    _report_require(len(identities) == count, "JUNIT_EXPECTED_CASE_COUNT")
    _report_require(len(set(identities)) == count, "JUNIT_DUPLICATE_CASE")
    if root.tag == "testsuites":
        for field, expected in (
            ("tests", str(count)),
            ("errors", "0"),
            ("failures", "0"),
            ("skipped", "0"),
        ):
            _report_require(
                root.get(field, expected) == expected, f"JUNIT_ROOT_{field.upper()}"
            )
    return identities


def _tap_identities(path: Path, count: int) -> list[str]:
    report = path.read_text(encoding="utf-8")
    summaries = re.findall(
        r"(?m)^# (tests|pass|fail|cancelled|skipped|todo) ([0-9]+)$", report
    )
    _report_require(len(summaries) == 6, "TAP_SUMMARY_COUNT")
    _report_require(
        dict(summaries)
        == {
            "tests": str(count),
            "pass": str(count),
            "fail": "0",
            "cancelled": "0",
            "skipped": "0",
            "todo": "0",
        },
        "TAP_SUMMARY_VALUES",
    )
    cases = re.findall(r"(?m)^[ ]*ok [0-9]+ - (.+)$", report)
    _report_require(len(cases) == count, "TAP_EXPECTED_CASE_COUNT")
    _report_require(len(set(cases)) == count, "TAP_DUPLICATE_CASE")
    _report_require(
        not re.search(r"(?im)^[ ]*(?:not ok\b|ok\b.*# (?:skip|todo)\b)", report),
        "TAP_CASE_NOT_PASSING",
    )
    return cases


def _report_digest(path: Path, count: int, name: str) -> str:
    try:
        _report_require(path.is_file(), "REPORT_NOT_FILE")
        _report_require(not path.is_symlink(), "REPORT_SYMLINK")
        _report_require(0 < path.stat().st_size <= 32 * 1024 * 1024, "REPORT_SIZE")
        identities = (
            _tap_identities(path, count)
            if path.suffix == ".tap"
            else _junit_identities(path, count)
        )
    except _ReportRejection as error:
        _report_diagnostic(name, error.args[0])
        raise ValueError("invalid mandatory report") from None
    except ElementTree.ParseError:
        _report_diagnostic(name, "XML_PARSE_ERROR")
        raise ValueError("invalid mandatory report") from None
    except (UnicodeError, LookupError):
        _report_diagnostic(name, "REPORT_ENCODING")
        raise ValueError("invalid mandatory report") from None
    except OSError:
        _report_diagnostic(name, "REPORT_IO_ERROR")
        raise ValueError("invalid mandatory report") from None
    except (ValueError, TypeError):
        _report_diagnostic(name, "REPORT_INVALID_VALUE")
        raise ValueError("invalid mandatory report") from None
    return _digest(sorted(identities))


def expected_evidence(lane: str) -> dict:
    counts = REPORT_COUNTS[lane]
    return {
        "manifest_sha256": _digest(
            {
                "counts": REPORT_COUNTS,
                "identity_digests": EXPECTED_IDENTITY_DIGESTS,
                "tap_reports": sorted(TAP_REPORTS),
            }
        ),
        "report_counts": counts,
        "total": sum(counts.values()),
    }


def verify_browser_diagnostic(report: Path, name: str) -> None:
    """Require the existing mandatory browser case without constructing Full evidence."""
    _require(name in {"wave5-us2", "wave5-us4", "wave5-us6"})
    _require(report.name == f"{name}.xml")
    _require_inventory(report.parent, {f"{name}.xml": name})
    if (
        _report_digest(report, REPORT_COUNTS["ordinary-stack"][name], name)
        != EXPECTED_IDENTITY_DIGESTS[name]
    ):
        _report_diagnostic(name, "IDENTITY_DIGEST_MISMATCH")
        _require(False)


def collect(lane: str, folder: Path) -> dict:
    """Validate the independently specified inventory before reports are destroyed."""
    _require(lane in REPORT_COUNTS)
    expected = expected_evidence(lane)
    filenames = {
        f"{name}.{'tap' if name in TAP_REPORTS else 'xml'}": name
        for name in expected["report_counts"]
    }
    _require_inventory(folder, filenames)
    evidence = {
        **expected,
        "report_identity_sha256": {
            name: _report_digest(
                folder / filename, expected["report_counts"][name], name
            )
            for filename, name in filenames.items()
        },
    }
    validate_evidence(lane, evidence)
    return evidence


def validate_evidence(lane: str, evidence: object) -> None:
    """Validate the sanitized evidence again at both seal and aggregate boundaries."""
    _require(lane in REPORT_COUNTS)
    expected = expected_evidence(lane)
    _require(
        type(evidence) is dict
        and set(evidence) == set(expected) | {"report_identity_sha256"}
    )
    _require(
        type(evidence["manifest_sha256"]) is str
        and evidence["manifest_sha256"] == expected["manifest_sha256"]
    )
    _require(type(evidence["total"]) is int and evidence["total"] == expected["total"])
    counts = evidence["report_counts"]
    _require(type(counts) is dict and counts == expected["report_counts"])
    _require(all(type(count) is int for count in counts.values()))
    digests = evidence["report_identity_sha256"]
    _require(type(digests) is dict and set(digests) == set(counts))
    _require(
        all(
            type(digest) is str and re.fullmatch(r"[0-9a-f]{64}", digest)
            for digest in digests.values()
        )
    )
    for name in expected["report_counts"]:
        if digests[name] != EXPECTED_IDENTITY_DIGESTS[name]:
            _report_diagnostic(name, "IDENTITY_DIGEST_MISMATCH")
            _require(False)
