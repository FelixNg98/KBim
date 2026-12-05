# -*- coding: utf-8 -*-
"""Comprehensive standalone unit tests for WorksharingInfo.pushbutton and worksharing_service."""

import ast
import os
import sys
import tempfile
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from Service import worksharing_service as ws_svc  # noqa: E402


# ---------------------------------------------------------------------------
# Lightweight Mocks for Revit Worksharing API (2021-2026+)
# ---------------------------------------------------------------------------

class FakeElementId(object):
    """Simulates Revit 2024+ ElementId (.Value)."""

    def __init__(self, val):
        self.Value = int(val)

    def __eq__(self, other):
        return isinstance(other, FakeElementId) and self.Value == other.Value

    def __hash__(self):
        return hash(self.Value)


FakeElementId.InvalidElementId = FakeElementId(-1)


class FakeLegacyElementId(object):
    """Simulates Revit 2021-2023 ElementId (.IntegerValue only)."""

    def __init__(self, val):
        self.IntegerValue = int(val)


class FakeWorksetId(object):
    """Simulates DB.WorksetId (.IntegerValue)."""

    def __init__(self, val):
        self.IntegerValue = int(val)


class FakeWorkset(object):
    def __init__(
        self,
        ws_id,
        name,
        kind="WorksetKind.UserWorkset",
        owner="",
        is_editable=False,
        is_open=True,
        is_visible_by_default=True,
    ):
        self.Id = FakeWorksetId(ws_id)
        self.Name = name
        self.Kind = kind
        self.Owner = owner
        self.IsEditable = is_editable
        self.IsOpen = is_open
        self.IsVisibleByDefault = is_visible_by_default


class FakeWorksetTable(object):
    def __init__(self, worksets, active_id=-1):
        self._by_id = dict((ws.Id.IntegerValue, ws) for ws in worksets)
        self._active_id = FakeWorksetId(active_id)

    def GetActiveWorksetId(self):
        return self._active_id

    def GetWorkset(self, ws_id):
        if ws_id is None:
            return None
        val = getattr(ws_id, "Value", getattr(ws_id, "IntegerValue", -1))
        return self._by_id.get(int(val))


class FakeTooltipInfo(object):
    def __init__(self, creator="", last_changed_by="", owner="", requesters=None):
        self.Creator = creator
        self.LastChangedBy = last_changed_by
        self.Owner = owner
        self._requesters = list(requesters) if requesters else []

    def GetRequesters(self):
        return list(self._requesters)


class FakeParam(object):
    def __init__(self, str_val="", int_val=-1):
        self._str = str_val
        self._int = int_val

    def AsString(self):
        return self._str

    def AsValueString(self):
        return self._str

    def AsInteger(self):
        return self._int


class FakeCategory(object):
    def __init__(self, name):
        self.Name = name


class FakeElementType(object):
    IsElementType = True

    def __init__(self, elem_id, name, family_name, category_name="Walls", ws_id=0):
        self.Id = elem_id
        self.Name = name
        self.FamilyName = family_name
        self.Category = FakeCategory(category_name)
        self.WorksetId = FakeWorksetId(ws_id)
        self.Pinned = False


class FakeElement(object):
    IsElementType = False

    def __init__(
        self,
        elem_id,
        name="Wall Instance",
        category_name="Walls",
        family_name="Basic Wall",
        type_id=None,
        ws_id=0,
        pinned=False,
        partition_param_name=None,
    ):
        self.Id = elem_id
        self.Name = name
        self.Category = FakeCategory(category_name)
        self.FamilyName = family_name
        self._type_id = type_id if type_id is not None else FakeElementId.InvalidElementId
        self.WorksetId = FakeWorksetId(ws_id) if ws_id is not None else None
        self.Pinned = pinned
        self._partition_param_name = partition_param_name

    def GetTypeId(self):
        return self._type_id

    def get_Parameter(self, bip):
        if bip == "ELEM_PARTITION_PARAM" and self._partition_param_name:
            return FakeParam(str_val=self._partition_param_name, int_val=99)
        return None


class FakeBasicFileInfo(object):
    def __init__(self, is_central=False, is_local=True, is_created_local=True, central_path="", fmt="2024"):
        self.IsCentral = is_central
        self.IsLocal = is_local
        self.IsCreatedLocal = is_created_local
        self.CentralPath = central_path
        self.Format = fmt
        self.SavedInVersion = "Autodesk Revit " + fmt
        self.disposed = False

    def Dispose(self):
        self.disposed = True


class FakeDocument(object):
    def __init__(
        self,
        title="Project_A.rvt",
        path_name="",
        is_workshared=True,
        is_detached=False,
        is_cloud=False,
        is_family=False,
        central_path="",
        cloud_path="",
        worksets=None,
        active_ws_id=-1,
        elements=None,
    ):
        self.Title = title
        self.PathName = path_name
        self.IsWorkshared = is_workshared
        self.IsDetached = is_detached
        self.IsModelInCloud = is_cloud
        self.IsFamilyDocument = is_family
        self._central_path = central_path
        self._cloud_path = cloud_path
        self._worksets = list(worksets) if worksets else []
        self._ws_table = FakeWorksetTable(self._worksets, active_ws_id)
        self._elements = {}
        for elem in (elements or []):
            val = getattr(elem.Id, "Value", getattr(elem.Id, "IntegerValue", -1))
            self._elements[int(val)] = elem

    def GetWorksharingCentralModelPath(self):
        if not self.IsWorkshared or self.IsDetached:
            raise RuntimeError("InvalidOperationException: no central path")
        return self._central_path or None

    def GetCloudModelPath(self):
        if not self.IsModelInCloud:
            raise RuntimeError("Not a cloud model")
        return self._cloud_path or None

    def GetWorksetTable(self):
        return self._ws_table

    def GetElement(self, eid):
        val = getattr(eid, "Value", getattr(eid, "IntegerValue", -1))
        return self._elements.get(int(val))


class FakeSelection(object):
    def __init__(self, ids):
        self._ids = list(ids)

    def GetElementIds(self):
        return list(self._ids)


class FakeUIDoc(object):
    def __init__(self, ids):
        self.Selection = FakeSelection(ids)


class FakeApp(object):
    def __init__(self, username="khanh.bim", version_number="2024"):
        self.Username = username
        self.VersionNumber = version_number
        self.VersionName = "Autodesk Revit " + version_number


class FakeDBModule(object):
    ElementId = FakeElementId
    ElementType = FakeElementType

    class BuiltInParameter(object):
        SYMBOL_NAME_PARAM = "SYMBOL_NAME_PARAM"
        ELEM_FAMILY_PARAM = "ELEM_FAMILY_PARAM"
        ELEM_PARTITION_PARAM = "ELEM_PARTITION_PARAM"

    class WorksetKind(object):
        UserWorkset = "WorksetKind.UserWorkset"

    class ModelPathUtils(object):
        @staticmethod
        def ConvertModelPathToUserVisiblePath(mp):
            return mp

    def __init__(self, tooltips=None, checkouts=None, updates=None, bfi=None, updates_raises=False):
        self._tooltips = tooltips or {}
        self._checkouts = checkouts or {}
        self._updates = updates or {}
        self._bfi = bfi
        self._updates_raises = updates_raises
        self._setup_dynamic_classes()

    def _setup_dynamic_classes(self):
        parent = self

        class _FilteredWorksetCollector(object):
            def __init__(self, doc):
                self._doc = doc
                self._kind = None

            def OfKind(self, kind):
                self._kind = kind
                return self

            def ToWorksets(self):
                return [ws for ws in self._doc._worksets if self._kind is None or ws.Kind == self._kind]

        class _WorksharingUtils(object):
            @staticmethod
            def GetWorksharingTooltipInfo(doc, eid):
                val = getattr(eid, "Value", getattr(eid, "IntegerValue", -1))
                return parent._tooltips.get(int(val))

            @staticmethod
            def GetCheckoutStatus(doc, eid):
                val = getattr(eid, "Value", getattr(eid, "IntegerValue", -1))
                return parent._checkouts.get(int(val), "CheckoutStatus.NotOwned")

            @staticmethod
            def GetModelUpdatesStatus(doc, eid):
                if parent._updates_raises:
                    raise RuntimeError("Central model unreachable")
                val = getattr(eid, "Value", getattr(eid, "IntegerValue", -1))
                return parent._updates.get(int(val), "ModelUpdatesStatus.CurrentWithCentral")

        class _BasicFileInfo(object):
            @staticmethod
            def Extract(path):
                return parent._bfi

        self.FilteredWorksetCollector = _FilteredWorksetCollector
        self.WorksharingUtils = _WorksharingUtils
        self.BasicFileInfo = _BasicFileInfo


# ---------------------------------------------------------------------------
# Unit Tests
# ---------------------------------------------------------------------------

class TestDocumentWorksharingInfo(unittest.TestCase):
    def test_non_workshared_project(self):
        doc = FakeDocument(title="Standalone.rvt", path_name=r"C:\Proj\Standalone.rvt", is_workshared=False)
        app = FakeApp("khanh", "2025")
        db = FakeDBModule()

        info = ws_svc.collect_document_worksharing_info(doc, app=app, db_module=db)
        self.assertFalse(info.is_workshared)
        self.assertEqual(info.model_role, "Non-Workshared Project")

        dlg = ws_svc.build_document_dialog_content(info)
        self.assertEqual(dlg.icon_kind, "Warning")
        self.assertIn("not workshared", dlg.main_instruction.lower())
        self.assertIn("Standalone.rvt", dlg.main_content)
        self.assertEqual(dlg.expanded_content, "")

    def test_family_document(self):
        doc = FakeDocument(title="Door.rfa", is_workshared=False, is_family=True)
        info = ws_svc.collect_document_worksharing_info(doc, app=FakeApp(), db_module=FakeDBModule())
        self.assertEqual(info.model_role, "Family Document (Non-Workshared)")

    def test_workshared_local_model_and_worksets(self):
        ws_list = [
            FakeWorkset(1, "Workset1", owner="khanh.bim", is_editable=True, is_open=True),
            FakeWorkset(2, "Shared Levels and Grids", owner="", is_editable=False, is_open=True),
            FakeWorkset(3, "MEP_HVAC", owner="engineer.b", is_editable=False, is_open=False, is_visible_by_default=False),
            FakeWorkset(4, "View_Level1", kind="WorksetKind.ViewWorkset"),
        ]
        bfi = FakeBasicFileInfo(is_central=False, is_local=True, central_path=r"\\server\Central.rvt", fmt="2024")
        with tempfile.NamedTemporaryFile(suffix=".rvt", delete=False) as tf:
            temp_path = tf.name
        try:
            doc = FakeDocument(
                title="Project_A_khanh.rvt",
                path_name=temp_path,
                is_workshared=True,
                central_path=r"\\server\Central.rvt",
                worksets=ws_list,
                active_ws_id=1,
            )
            db = FakeDBModule(bfi=bfi)
            info = ws_svc.collect_document_worksharing_info(doc, app=FakeApp("khanh.bim", "2024"), db_module=db)

            self.assertTrue(bfi.disposed)
            self.assertTrue(info.is_workshared)
            self.assertEqual(info.model_role, "Workshared Local Model")
            self.assertEqual(info.central_model_path, r"\\server\Central.rvt")
            self.assertEqual(info.total_workset_count, 3)  # ViewWorkset excluded
            self.assertEqual(info.open_workset_count, 2)
            self.assertEqual(info.closed_workset_count, 1)
            self.assertEqual(info.editable_workset_count, 1)
            self.assertEqual(info.owned_by_others_count, 1)
            self.assertEqual(info.active_workset.name, "Workset1")
            self.assertEqual([w.name for w in info.user_worksets], ["MEP_HVAC", "Shared Levels and Grids", "Workset1"])

            dlg = ws_svc.build_document_dialog_content(info)
            self.assertEqual(dlg.icon_kind, "Information")
            self.assertIn("Workset1", dlg.main_content)
            self.assertIn("MEP_HVAC (engineer.b)", dlg.main_content)
            self.assertIn("* [Active] Workset1", dlg.expanded_content)
            self.assertIn("Hidden by default", dlg.expanded_content)
            self.assertIn("User: khanh.bim", dlg.footer_text)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_central_model_opened_directly_warning(self):
        bfi = FakeBasicFileInfo(is_central=True, is_local=False, is_created_local=False, fmt="2024")
        with tempfile.NamedTemporaryFile(suffix=".rvt", delete=False) as tf:
            temp_path = tf.name
        try:
            doc = FakeDocument(
                title="Central.rvt",
                path_name=temp_path,
                is_workshared=True,
                central_path=temp_path,
            )
            info = ws_svc.collect_document_worksharing_info(doc, app=FakeApp(), db_module=FakeDBModule(bfi=bfi))
            self.assertTrue(info.is_central_opened_directly)
            self.assertTrue(bfi.disposed)

            dlg = ws_svc.build_document_dialog_content(info)
            self.assertEqual(dlg.icon_kind, "Warning")
            self.assertIn("Central Model Opened Directly", dlg.main_instruction)
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_detached_and_cloud_models(self):
        detached_doc = FakeDocument(title="Detached.rvt", is_workshared=True, is_detached=True)
        detached_info = ws_svc.collect_document_worksharing_info(detached_doc, app=FakeApp(), db_module=FakeDBModule())
        self.assertEqual(detached_info.model_role, "Detached from Central")
        dlg = ws_svc.build_document_dialog_content(detached_info)
        self.assertEqual(dlg.icon_kind, "Warning")

        cloud_doc = FakeDocument(
            title="CloudModel",
            is_workshared=True,
            is_cloud=True,
            cloud_path="BIM 360://Hub/Project/CloudModel.rvt",
        )
        cloud_info = ws_svc.collect_document_worksharing_info(cloud_doc, app=FakeApp(), db_module=FakeDBModule())
        self.assertEqual(cloud_info.model_role, "Cloud Workshared Model (ACC / BIM 360)")
        self.assertEqual(cloud_info.central_model_path, "BIM 360://Hub/Project/CloudModel.rvt")

    def test_workset_dialog_truncation_vs_full_report(self):
        many_ws = [FakeWorkset(i, "WS_{0:02d}".format(i)) for i in range(1, 41)]
        doc = FakeDocument(worksets=many_ws, active_ws_id=1)
        info = ws_svc.collect_document_worksharing_info(doc, app=FakeApp(), db_module=FakeDBModule())
        dlg = ws_svc.build_document_dialog_content(info)
        self.assertIn("... and 10 more workset(s)", dlg.expanded_content)
        self.assertIn("WS_40", dlg.full_report_text)
        self.assertNotIn("WS_40", dlg.expanded_content)


class TestElementWorksharingInfo(unittest.TestCase):
    def test_single_element_full_details_and_warnings(self):
        ws1 = FakeWorkset(10, "ARCH_Walls", owner="user.b", is_editable=False, is_open=True)
        wall_type = FakeElementType(FakeElementId(500), "Generic - 200mm", "Basic Wall", "Walls", ws_id=10)
        wall = FakeElement(
            FakeElementId(123456),
            name="Basic Wall",
            category_name="Walls",
            family_name="Basic Wall",
            type_id=FakeElementId(500),
            ws_id=10,
            pinned=True,
        )
        doc = FakeDocument(worksets=[ws1], active_ws_id=10, elements=[wall_type, wall])
        db = FakeDBModule(
            tooltips={
                123456: FakeTooltipInfo(
                    creator="architect.a",
                    last_changed_by="user.b",
                    owner="user.b",
                    requesters=["khanh.bim"],
                )
            },
            checkouts={123456: "CheckoutStatus.OwnedByOtherUser"},
            updates={123456: "ModelUpdatesStatus.UpdatedInCentral"},
        )

        doc_info = ws_svc.collect_document_worksharing_info(doc, app=FakeApp(), db_module=db)
        elem_info = ws_svc.collect_element_worksharing_info(doc, wall, db_module=db)

        self.assertEqual(elem_info.element_id, 123456)
        self.assertEqual(elem_info.creator, "architect.a")
        self.assertEqual(elem_info.last_changed_by, "user.b")
        self.assertEqual(elem_info.owner, "user.b")
        self.assertEqual(elem_info.requesters, ["khanh.bim"])
        self.assertEqual(elem_info.workset_name, "ARCH_Walls")
        self.assertTrue(elem_info.is_pinned)
        self.assertTrue(elem_info.has_attention_flag)

        dlg = ws_svc.build_element_dialog_content(doc_info, elem_info)
        self.assertEqual(dlg.icon_kind, "Warning")
        self.assertIn("Walls", dlg.main_instruction)
        self.assertIn("123456", dlg.main_instruction)
        self.assertIn("architect.a", dlg.main_content)
        self.assertIn("Updated in Central (Reload Latest!)", dlg.main_content)
        self.assertIn("khanh.bim", dlg.main_content)
        self.assertIn("ARCH_Walls", dlg.main_content)
        self.assertIn("Reload Latest before editing", dlg.main_content)
        self.assertIn("[Document Worksharing Context]", dlg.expanded_content)

    def test_legacy_element_id_and_partition_param_fallback_and_offline_central(self):
        elem = FakeElement(
            FakeLegacyElementId(777),
            name="Column 1",
            category_name="Structural Columns",
            ws_id=None,
            partition_param_name="STR_Columns",
        )
        doc = FakeDocument(is_workshared=True, is_detached=True, elements=[elem])
        db = FakeDBModule(
            tooltips={777: FakeTooltipInfo(creator="eng.1", last_changed_by="eng.2", owner="")},
            checkouts={777: "CheckoutStatus.NotOwned"},
            updates_raises=True,
        )

        elem_info = ws_svc.collect_element_worksharing_info(doc, elem, db_module=db)
        self.assertEqual(elem_info.element_id, 777)
        self.assertEqual(elem_info.workset_name, "STR_Columns")
        self.assertEqual(elem_info.model_updates_status, "Unavailable")
        self.assertIn("Unavailable", elem_info.model_updates_status_label)

    def test_multi_element_selection_dedup_summary_and_truncation(self):
        ws1 = FakeWorkset(1, "Workset1")
        ws2 = FakeWorkset(2, "Workset2")
        elements = []
        tooltips = {}
        checkouts = {}
        updates = {}
        ids = []
        for idx in range(1, 31):
            eid = FakeElementId(1000 + idx)
            ws_id = 1 if idx <= 20 else 2
            elements.append(FakeElement(eid, category_name="Walls", ws_id=ws_id))
            tooltips[1000 + idx] = FakeTooltipInfo(
                creator="userA" if idx % 2 == 0 else "userB",
                last_changed_by="khanh",
                owner="otherUser" if idx == 1 else "",
            )
            checkouts[1000 + idx] = (
                "CheckoutStatus.OwnedByOtherUser" if idx == 1 else "CheckoutStatus.NotOwned"
            )
            updates[1000 + idx] = (
                "ModelUpdatesStatus.UpdatedInCentral" if idx == 2 else "ModelUpdatesStatus.CurrentWithCentral"
            )
            ids.append(eid)

        # Duplicate first ID and add InvalidElementId to test deduplication/filtering
        ids.append(FakeElementId(1001))
        ids.append(FakeElementId.InvalidElementId)

        doc = FakeDocument(worksets=[ws1, ws2], active_ws_id=1, elements=elements)
        uidoc = FakeUIDoc(ids)
        db = FakeDBModule(tooltips=tooltips, checkouts=checkouts, updates=updates)

        doc_info = ws_svc.collect_document_worksharing_info(doc, app=FakeApp(), db_module=db)
        selected = ws_svc.collect_selected_elements_worksharing_info(doc, uidoc, db_module=db)
        self.assertEqual(len(selected), 30)

        dlg = ws_svc.build_multi_element_dialog_content(doc_info, selected)
        self.assertEqual(dlg.icon_kind, "Warning")
        self.assertIn("30 Selected Elements", dlg.main_instruction)
        self.assertIn("Workset1 (20), Workset2 (10)", dlg.main_content)
        self.assertIn("1 element(s) out of date", dlg.main_content)
        self.assertIn("1 element(s) currently owned by other user(s)", dlg.main_content)
        self.assertIn("... and 5 more element(s)", dlg.expanded_content)
        self.assertIn("ID 1030", dlg.full_report_text)
        self.assertNotIn("ID 1030", dlg.expanded_content)


class TestBundleAndCompatibility(unittest.TestCase):
    def test_bundle_files_exist(self):
        bundle_dir = os.path.join(
            REPO_ROOT,
            "KTool.tab",
            "Analysis.panel",
            "WorksharingInfo.pushbutton",
        )
        for fname in ("script.py", "bundle.yaml", "README.md", "icon.png", "icon.dark.png"):
            fpath = os.path.join(bundle_dir, fname)
            self.assertTrue(os.path.isfile(fpath), "Missing required bundle file: " + fpath)

    def test_ironpython_compatible_syntax_no_fstrings(self):
        files_to_check = [
            os.path.join(LIB_DIR, "Service", "worksharing_service.py"),
            os.path.join(
                REPO_ROOT,
                "KTool.tab",
                "Analysis.panel",
                "WorksharingInfo.pushbutton",
                "script.py",
            ),
        ]
        for fpath in files_to_check:
            with open(fpath, "r", encoding="utf-8") as fh:
                source = fh.read()
            tree = ast.parse(source, filename=fpath)
            for node in ast.walk(tree):
                self.assertFalse(
                    isinstance(node, ast.JoinedStr),
                    "f-string found in {0} (breaks IronPython 2.7 compatibility)".format(fpath),
                )


if __name__ == "__main__":
    unittest.main()
