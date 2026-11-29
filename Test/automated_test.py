"""Yes, this whole file was created using AI. As it was only to test my own programming it was simpler and smarter to let an ai test my code instead of writing it all myself."""

import ast
import contextlib
import builtins
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

all_tests_passed = True
ISSUES_URL = "https://github.com/alessioiskuhl/Routine-Tracker/issues"

MAIN_PATH = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "routine-tracker"
    / "main.py"
)


def expect_exception(exception_type, callback, message=None):
    try:
        callback()
    except exception_type as error:
        if message is not None and message not in str(error):
            raise AssertionError(
                f"Expected {exception_type.__name__} containing {message!r}, "
                f"got {str(error)!r}"
            ) from error
        return
    except Exception as error:
        raise AssertionError(
            f"Expected {exception_type.__name__}, got {type(error).__name__}"
        ) from error
    raise AssertionError(f"Expected {exception_type.__name__} to be raised")


def load_isolated_module(temp_dir):
    isolated_source = Path(temp_dir) / "app"
    isolated_source.mkdir()
    isolated_main_path = isolated_source / "main.py"
    isolated_functions_path = isolated_source / "functions.py"
    shutil.copy2(MAIN_PATH, isolated_main_path)
    shutil.copy2(MAIN_PATH.with_name("functions.py"), isolated_functions_path)

    previous_functions = sys.modules.pop("functions", None)
    sys.path.insert(0, str(isolated_source))
    try:
        spec = importlib.util.spec_from_file_location(
            "functions", isolated_functions_path
        )
        if spec is None or spec.loader is None:
            raise ImportError(f"Unable to load {isolated_functions_path}")
        functions_module = importlib.util.module_from_spec(spec)
        sys.modules["functions"] = functions_module
        spec.loader.exec_module(functions_module)

        source = isolated_main_path.read_text(encoding="utf-8")
        syntax_tree = ast.parse(source, filename=str(isolated_main_path))

        def is_interactive_cli(statement):
            return isinstance(statement, ast.Try) and any(
                isinstance(node, ast.Name)
                and node.id == "action"
                and isinstance(node.ctx, ast.Store)
                for node in ast.walk(statement)
            )

        def is_qt_event_loop(statement):
            if not isinstance(statement, ast.Expr):
                return False
            call = statement.value
            return (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == "exit"
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == "app"
                and len(call.args) == 1
                and isinstance(call.args[0], ast.Call)
                and isinstance(call.args[0].func, ast.Attribute)
                and call.args[0].func.attr == "exec"
                and isinstance(call.args[0].func.value, ast.Name)
                and call.args[0].func.value.id == "app"
            )

        syntax_tree.body = [
            statement
            for statement in syntax_tree.body
            if not is_interactive_cli(statement) and not is_qt_event_loop(statement)
        ]
        namespace = {
            "__name__": "routine_tracker_under_test",
            "__file__": str(isolated_main_path),
        }
        exec(compile(syntax_tree, str(isolated_main_path), "exec"), namespace)
        window = namespace.get("window")
        app = namespace.get("app")
        if window is not None and app is not None:
            window.setWindowModality(namespace["Qt"].WindowModality.ApplicationModal)
            window.setEnabled(False)
            app.processEvents()
        return namespace, functions_module
    finally:
        sys.path.remove(str(isolated_source))
        sys.modules.pop("functions", None)
        if previous_functions is not None:
            sys.modules["functions"] = previous_functions


def print_test_report(results):
    failures = [name for name, passed, _ in results if not passed]
    passed_count = len(results) - len(failures)
    print(f"TEST REPORT: {passed_count} passed, {len(failures)} failed")
    if failures:
        print(f"Failed checks: {', '.join(failures)}")
        print(f"Report an issue: {ISSUES_URL}")


def run_tests():
    global all_tests_passed

    all_tests_passed = True
    test_results = []
    with tempfile.TemporaryDirectory(prefix="routine_tracker_tests_") as temp_dir:
        temp_dir_path = Path(temp_dir)
        try:
            module, functions_module = load_isolated_module(temp_dir)
        except Exception as error:
            all_tests_passed = False
            print(f"\033[91mFAIL module setup: {error}\033[0m")
            test_results.append(("module setup", False, str(error)))
            print_test_report(test_results)
            raise SystemExit(1) from error

        day_number = module["current_day"]
        base_name = "Automated Smoke Routine"
        editor_name = "Automated Editor Routine"
        renamed_base_name = "Directly Renamed Routine"
        adder = module["routine_adder"]()
        clearer = module["routine_clearer"]()
        editor = module["routine_edit"]()
        progress = module["routine_progress"]()
        day_name = adder._normalize_day(day_number)

        def check(name, callback):
            global all_tests_passed
            try:
                callback()
            except Exception as error:
                all_tests_passed = False
                test_results.append((name, False, str(error)))
                print(f"\033[91mFAIL {name}: {error}\033[0m")
            else:
                test_results.append((name, True, None))
                print(f"\033[92mPASS {name}\033[0m")

        def test_routine_files_created():
            for filename in functions_module.routine_adder.DAY_FILES.values():
                routine_path = functions_module.routines_folder / filename
                assert routine_path.is_file(), f"Missing routine file: {filename}"
                data = json.loads(routine_path.read_text(encoding="utf-8"))
                assert "routines" in data
                assert f"progress{module['current_date']}" in data
            statistics_path = functions_module.statistics_folder / "statistics.json"
            assert statistics_path.is_file()
            statistics = json.loads(statistics_path.read_text(encoding="utf-8"))
            assert len(statistics["statistics"]) == 1

        def test_progress_normalize_day():
            method = module["routine_progress"]._normalize_day
            assert method(2) == "tuesday"
            assert method("SUNDAY") == "sunday"

        def test_progress_init():
            instance = module["routine_progress"]()
            assert instance.today == day_number
            assert instance.current_date == module["current_date"]

        def test_progress_get_current_routines():
            assert progress.get_current_routines() == []

        def test_adder_normalize_day():
            assert adder._normalize_day(3) == "wednesday"
            assert adder._normalize_day("MONDAY") == "monday"

        def test_adder_load_data():
            path, data = adder._load_data(day_number)
            assert path.name == f"{day_name}_routines.json"
            assert data["routines"] == []

        def test_adder_save_data():
            path = Path(temp_dir) / "save_test.json"
            expected = {"routines": [{"name": "saved"}]}
            adder._save_data(path, expected)
            assert json.loads(path.read_text(encoding="utf-8")) == expected

        def test_adder_routine():
            result = adder.routine(day_number, base_name, None, None, None)
            assert "Successfully added" in result
            expect_exception(
                Exception,
                lambda: adder.routine(day_number, base_name, None, None, None),
            )

        def test_adder_set_field():
            result = adder._set_field(day_number, base_name, "note", "test-note")
            assert "Successfully added note" in result
            expect_exception(
                AssertionError,
                lambda: adder._set_field(day_number, "missing", "note", "value"),
            )

        def test_adder_time():
            assert "Successfully added time" in adder.time(
                day_number, base_name, "08:00"
            )

        def test_adder_duration():
            assert "Successfully added duration" in adder.duration(
                day_number, base_name, 10
            )

        def test_adder_subdurations():
            assert "Successfully added subdurations" in adder.subdurations(
                day_number, base_name, [4, 6]
            )

        def test_progress_complete():
            adder.routine(day_number, "Progress Routine", None, None, None)
            progress.complete("Progress Routine", day_name)
            data = adder._load_data(day_number)[1]
            assert f"completed Progress Routine" in data[
                f"progress{module['current_date']}"
            ]
            stats = json.loads(
                (functions_module.statistics_folder / "statistics.json").read_text(
                    encoding="utf-8"
                )
            )["statistics"][0]
            assert stats[f"completions today ({module['current_date']})"] == 1

        def test_progress_complete_missing_routine():
            write_day("thursday", [], [])
            adder.routine("thursday", "One Completion", None, None, None)
            tracker = functions_module.routine_progress()
            expect_exception(
                ValueError,
                lambda: tracker.complete("Missing", "thursday"),
                "No routine named Missing",
            )

        def test_progress_complete_duplicate():
            write_day("thursday", [], [])
            adder.routine("thursday", "One Completion", None, None, None)
            path, _ = adder._load_data("thursday")
            stats_path = functions_module.statistics_folder / "statistics.json"
            stats_before = json.loads(stats_path.read_text(encoding="utf-8"))[
                "statistics"
            ][0][f"completions all time"]
            tracker = functions_module.routine_progress()
            tracker.complete("One Completion", "thursday")
            once = json.loads(stats_path.read_text(encoding="utf-8"))["statistics"][0][
                "completions all time"
            ]
            assert once == stats_before + 1
            tracker.complete("One Completion", "thursday")
            twice = json.loads(stats_path.read_text(encoding="utf-8"))["statistics"][0][
                "completions all time"
            ]
            progress_entries = json.loads(path.read_text(encoding="utf-8"))[
                f"progress{functions_module.current_date}"
            ]
            assert twice == once, "duplicate completion must not increment statistics"
            assert progress_entries == ["completed One Completion"]

        def test_initialize_is_idempotent_for_existing_routines():
            path = write_day("friday", [{"name": "Preserve Existing"}], [])
            before = json.loads(path.read_text(encoding="utf-8"))
            with patch.object(functions_module, "current_day", "monday"):
                functions_module.initialize()
            after = json.loads(path.read_text(encoding="utf-8"))
            assert after["routines"] == before["routines"]

        def test_initialize_rolls_over_statistics_and_progress():
            root = Path(temp_dir) / "rollover"
            routines_dir = root / "Routines"
            statistics_dir = root / "Statistics"
            routines_dir.mkdir(parents=True)
            statistics_dir.mkdir()
            today = "2099-01-02"
            routine_data = {"routines": [{"name": "Today"}]}
            for filename in functions_module.routine_adder.DAY_FILES.values():
                contents = (
                    routine_data
                    if filename == "monday_routines.json"
                    else {"routines": [], f"progress{today}": []}
                )
                (routines_dir / filename).write_text(
                    json.dumps(contents), encoding="utf-8"
                )

            old_year = functions_module.datetime.today().year - 1
            stats = {
                "completions today (2099-01-01)": 7,
                "completions yesterday (2098-12-31)": 2,
                "remaining routines today (2099-01-01)": 3,
                "Current streak status (2099-01-01)": "active",
                "completions this week (52)": 11,
                "completions last week (51)": 4,
                "completions this month (12)": 13,
                "completions last month (11)": 5,
                f"completions this year ({old_year})": 17,
                f"completions last year ({old_year - 1})": 6,
            }
            stats_path = statistics_dir / "statistics.json"
            stats_path.write_text(
                json.dumps({"statistics": [stats]}), encoding="utf-8"
            )

            with patch.object(functions_module, "routines_folder", routines_dir):
                with patch.object(
                    functions_module, "statistics_folder", statistics_dir
                ):
                    with patch.object(functions_module, "current_day", 1):
                        with patch.object(
                            functions_module, "current_date", today
                        ), patch.object(
                            functions_module, "yesterday_date", "2099-01-01"
                        ), patch.object(
                            functions_module, "current_week", 1
                        ), patch.object(
                            functions_module, "current_month", 1
                        ):
                            with contextlib.redirect_stdout(io.StringIO()):
                                functions_module.initialize()

                            rollover_stats = json.loads(
                                stats_path.read_text(encoding="utf-8")
                            )["statistics"][0]
                            assert rollover_stats["completions today (2099-01-02)"] == 0
                            assert rollover_stats["completions yesterday (2099-01-01)"] == 7
                            assert rollover_stats["remaining routines today (2099-01-02)"] == 0
                            assert rollover_stats["completions this week (1)"] == 0
                            assert rollover_stats["completions last week (52)"] == 11
                            assert rollover_stats["completions this month (1)"] == 0
                            assert rollover_stats["completions last month (12)"] == 13
                            assert rollover_stats[
                                f"completions this year ({functions_module.datetime.today().year})"
                            ] == 0
                            assert rollover_stats[
                                f"completions last year ({old_year})"
                            ] == 17

                            monday_path = routines_dir / "monday_routines.json"
                            monday_data = json.loads(
                                monday_path.read_text(encoding="utf-8")
                            )
                            assert monday_data[f"progress{today}"] == [
                                {"routine_Today_completed": False}
                            ]

                            next_date = "2099-01-03"
                            monday_data[f"progress{today}"] = ["stale progress"]
                            monday_path.write_text(
                                json.dumps(monday_data), encoding="utf-8"
                            )
                            with patch.object(
                                functions_module, "current_date", next_date
                            ):
                                with contextlib.redirect_stdout(io.StringIO()):
                                    functions_module.initialize()
                            monday_data = json.loads(
                                monday_path.read_text(encoding="utf-8")
                            )
                            assert f"progress{today}" not in monday_data
                            assert monday_data[f"progress{next_date}"] == [
                                {"routine_Today_completed": False}
                            ]

        def test_initialize_reports_each_creation_error():
            filenames = list(functions_module.routine_adder.DAY_FILES.values())
            filenames.append("statistics.json")
            original_open = builtins.open
            initial_stats = json.loads(
                (
                    functions_module.statistics_folder / "statistics.json"
                ).read_text(encoding="utf-8")
            )

            for index, failed_filename in enumerate(filenames):
                root = Path(temp_dir) / f"creation_error_{index}"
                routines_dir = root / "Routines"
                statistics_dir = root / "Statistics"
                routines_dir.mkdir(parents=True)
                statistics_dir.mkdir()
                for filename in functions_module.routine_adder.DAY_FILES.values():
                    (routines_dir / filename).write_text(
                        json.dumps(
                            {
                                "routines": [],
                                f"progress{functions_module.current_date}": [],
                            }
                        ),
                        encoding="utf-8",
                    )
                (statistics_dir / "statistics.json").write_text(
                    json.dumps(initial_stats), encoding="utf-8"
                )

                def fail_selected_create(file, *args, **kwargs):
                    mode = args[0] if args else kwargs.get("mode", "r")
                    if Path(file).name == failed_filename and mode == "x":
                        raise OSError("simulated create failure")
                    return original_open(file, *args, **kwargs)

                output = io.StringIO()
                with patch.object(functions_module, "routines_folder", routines_dir):
                    with patch.object(
                        functions_module, "statistics_folder", statistics_dir
                    ), patch("builtins.open", side_effect=fail_selected_create):
                        with contextlib.redirect_stdout(output):
                            functions_module.initialize()
                assert (
                    f"An error occurred while creating or writing to {failed_filename}"
                    in output.getvalue()
                )

        def test_clearer_normalize_day():
            assert clearer._normalize_day(4) == "thursday"
            assert clearer._normalize_day("SATURDAY") == "saturday"

        def test_clearer_load_data():
            path, data = clearer._load_data(day_number)
            assert path.name == f"{day_name}_routines.json"
            assert any(item["name"] == base_name for item in data["routines"])

        def test_clearer_save_data():
            path = Path(temp_dir) / "clear_save_test.json"
            expected = {"routines": []}
            clearer._save_data(path, expected)
            assert json.loads(path.read_text(encoding="utf-8")) == expected

        def test_edit_normalize_day():
            assert editor._normalize_day(5) == "friday"
            assert editor._normalize_day("SUNDAY") == "sunday"

        def test_edit_load_data():
            path, data = editor._load_data(day_number)
            assert path.name == f"{day_name}_routines.json"
            assert any(item["name"] == base_name for item in data["routines"])

        def test_edit_save_data():
            path = Path(temp_dir) / "edit_save_test.json"
            expected = {"routines": [{"name": "edited"}]}
            editor._save_data(path, expected)
            assert json.loads(path.read_text(encoding="utf-8")) == expected

        def test_edit_name_internal():
            result = editor._edit_name(day_number, base_name, renamed_base_name)
            assert "Successfully edited" in result

        def test_edit_field_internal():
            result = editor._edit_field(
                day_number, renamed_base_name, "note", "edited-note"
            )
            assert "Successfully edited note" in result

        def test_edit_name():
            adder.routine(day_number, editor_name, "07:00", 20, [10, 10])
            assert "Successfully edited" in editor.name(
                day_number, editor_name, "Edited Routine"
            )

        def test_edit_time():
            assert "Successfully edited time" in editor.time(
                day_number, renamed_base_name, "09:00"
            )

        def test_edit_subdurations():
            assert "Successfully edited subdurations" in editor.subdurations(
                day_number, renamed_base_name, [4, 6]
            )

        def test_clearer_clear_field_internal():
            result = clearer._clear_field(
                day_number, renamed_base_name, "note"
            )
            assert "Successfully cleared note" in result

        def test_clearer_time():
            assert "Successfully cleared time" in clearer.time(
                day_number, renamed_base_name
            )

        def test_clearer_subdurations():
            assert "Successfully cleared subdurations" in clearer.subdurations(
                day_number, renamed_base_name
            )

        def test_clearer_clear_routine_internal():
            adder.routine(day_number, "Direct Clear Routine", None, None, None)
            assert "Successfully cleared" in clearer._clear_routine(
                day_number, "Direct Clear Routine"
            )

        def test_clearer_routine():
            assert "Successfully cleared" in clearer.routine(
                day_number, renamed_base_name
            )

        def test_editor_init():
            instance = module["routine_editor"]()
            assert all(
                hasattr(instance, attribute)
                for attribute in ("add", "clear", "edit", "progress", "table")
            )

        def test_playbox_timer_sequence():
            play_box = module["PlayBox"]()
            try:
                with patch.object(module["routine"].progress, "complete"):
                    play_box.start([1, 1], "Timer Routine", day_name)
                    assert play_box.timer.interval() == 1000
                    assert play_box.remaining == 60
                    play_box.timer.stop()

                    play_box.remaining = 45
                    play_box.pause()
                    play_box.unpause()
                    assert play_box.remaining == 45
                    assert play_box.timer.interval() == 1000
                    assert play_box.timer.isActive()
                    play_box.timer.stop()
                    play_box.remaining = 5
                    play_box.updateLabel()
                    assert play_box.remaining == 4
                    assert "4 of 60 seconds remaining" in play_box.textLabel.text()

                    play_box.remaining = 1
                    with patch.object(module["QMessageBox"], "information"):
                        play_box.updateLabel()
                    assert play_box.subduration_index == 1
                    assert play_box.remaining == 60
                    assert play_box.timer.isActive()
                    play_box.timer.stop()

                    play_box.remaining = 1
                    with patch.object(module["QMessageBox"], "information"):
                        play_box.updateLabel()
                    assert play_box.subduration_index == 2
                    assert not play_box.timer.isActive()
            finally:
                play_box.timer.stop()
                play_box.close()

        def test_playbox_reset_next_and_empty_durations():
            play_box = module["PlayBox"]()
            completed = []
            with patch.object(
                module["routine"].progress,
                "complete",
                side_effect=lambda *args: completed.append(args),
            ), patch.object(module["QMessageBox"], "information"):
                play_box.start([1, 2], "Controls", "monday")
                play_box.timer.stop()
                play_box.remaining = 5
                play_box.reset_routine()
                assert play_box.remaining == 60
                assert play_box.timer.isActive()
                play_box.timer.stop()
                play_box.next_subduration()
                assert play_box.subduration_index == 1
                assert play_box.remaining == 120
                assert play_box.timer.isActive()
                play_box.timer.stop()
                play_box.next_subduration()
                assert not play_box.timer.isActive()
                assert completed == [("Controls", "monday")]
                play_box.close()

                empty_box = module["PlayBox"]()
                empty_box.start([], "Empty", "monday")
                assert not empty_box.timer.isActive()
                assert completed[-1] == ("Empty", "monday")
                empty_box.close()

                zero_box = module["PlayBox"]()
                zero_box.start([0, 1], "Skip Zero", "monday")
                assert zero_box.subduration_index == 1
                assert zero_box.remaining == 60
                zero_box.timer.stop()
                zero_box.close()

        def test_playbox_reports_completion_errors():
            for action in ("empty", "next"):
                play_box = module["PlayBox"]()
                with patch.object(
                    module["routine"].progress,
                    "complete",
                    side_effect=ValueError("completion failed"),
                ), patch.object(
                    module["QMessageBox"], "information"
                ), patch.object(module["QMessageBox"], "critical") as critical:
                    if action == "empty":
                        play_box.start([], "Error Routine", "monday")
                    else:
                        play_box.start([1], "Error Routine", "monday")
                        play_box.next_subduration()
                    assert critical.call_args.args[2].endswith("completion failed")
                play_box.close()

        def write_day(day, routines, progress=None):
            day_name = functions_module.routine_adder._normalize_day(day)
            path = functions_module.routines_folder / f"{day_name}_routines.json"
            payload = {
                "routines": routines,
                f"progress{functions_module.current_date}": (
                    [] if progress is None else progress
                ),
            }
            path.write_text(json.dumps(payload), encoding="utf-8")
            return path

        def test_all_day_normalizers_and_invalid_numbers():
            normalizers = (
                functions_module.routine_progress._normalize_day,
                functions_module.routine_adder._normalize_day,
                functions_module.routine_clearer._normalize_day,
                functions_module.routine_edit._normalize_day,
                functions_module.table_display._normalize_day,
            )
            weekdays = (
                "monday",
                "tuesday",
                "wednesday",
                "thursday",
                "friday",
                "saturday",
                "sunday",
            )
            for normalize in normalizers:
                for number, weekday in enumerate(weekdays, start=1):
                    assert normalize(number) == weekday
                    assert normalize(weekday.upper()) == weekday
                expect_exception(KeyError, lambda: normalize(0))
                expect_exception(KeyError, lambda: normalize(8))

        def test_adder_invalid_fields_and_subduration_validation():
            adder.routine("monday", "Validation Routine", "08:00", 10, None)
            expect_exception(
                Exception,
                lambda: adder.routine("monday", "Validation Routine", None, None, None),
            )
            expect_exception(
                AssertionError,
                lambda: adder.time("monday", "Validation Routine", "09:00"),
            )
            expect_exception(
                AssertionError,
                lambda: adder.duration("monday", "Validation Routine", 20),
            )
            expect_exception(
                ValueError,
                lambda: adder.subdurations(
                    "monday", "Validation Routine", "5,not-a-number"
                ),
            )
            expect_exception(
                ValueError,
                lambda: adder.subdurations("monday", "Validation Routine", [4, 5]),
            )
            expect_exception(
                AssertionError,
                lambda: adder.time("monday", "Missing Routine", "09:00"),
            )

        def test_editor_rejects_missing_values_and_invalid_subdurations():
            adder.routine("tuesday", "Edit Validation", None, 10, None)
            expect_exception(
                AssertionError,
                lambda: editor.name("tuesday", "Edit Validation", "Edit Validation"),
            )
            expect_exception(
                AssertionError,
                lambda: editor.time("tuesday", "Edit Validation", "09:00"),
            )
            expect_exception(
                ValueError,
                lambda: editor.subdurations(
                    "tuesday", "Edit Validation", "3,not-a-number"
                ),
            )
            expect_exception(
                ValueError,
                lambda: editor.subdurations("tuesday", "Edit Validation", [2, 3]),
            )
            expect_exception(
                AssertionError,
                lambda: editor.name("tuesday", "Missing Routine", "New Name"),
            )
            expect_exception(
                AssertionError,
                lambda: editor.time("tuesday", "Missing Routine", "09:00"),
            )
            adder._set_field("tuesday", "Edit Validation", "time", "09:00")
            assert "Successfully edited time" in editor.time(
                "tuesday", "Edit Validation", "10:00"
            )

        def test_clearer_rejects_missing_routines_and_empty_fields():
            adder.routine("wednesday", "Clear Validation", None, None, None)
            expect_exception(
                AssertionError,
                lambda: clearer.routine("wednesday", "Missing Routine"),
            )
            expect_exception(
                AssertionError,
                lambda: clearer.time("wednesday", "Clear Validation"),
            )
            expect_exception(
                AssertionError,
                lambda: clearer._clear_field("wednesday", "Missing Routine", "time"),
            )
            adder._set_field("wednesday", "Clear Validation", "time", "10:00")
            clearer.time("wednesday", "Clear Validation")
            expect_exception(
                AssertionError,
                lambda: clearer.time("wednesday", "Clear Validation"),
            )


        def test_table_display_populated_empty_and_missing_progress():
            display = functions_module.table_display()
            table = module["QTableWidget"](10, 5)
            saved_path = Path(temp_dir) / "table_save_test.json"
            saved_data = {"routines": [{"name": "Saved"}]}
            display._save_data(saved_path, saved_data)
            assert json.loads(saved_path.read_text(encoding="utf-8")) == saved_data
            write_day(
                "monday",
                [
                    {
                        "name": "Displayed",
                        "time": "11:15",
                        "duration": 30,
                        "subdurations": [10, 20],
                    },
                    {
                        "name": "Not Displayed As Complete",
                        "time": "12:00",
                        "duration": 0,
                        "subdurations": None,
                    },
                ],
                ["completed Displayed"],
            )
            assert display.display("monday", table) is True, "populated table failed"
            assert table.item(1, 0).text() == "Displayed", table.item(1, 0).text()
            assert table.item(1, 2).text() == "30 min", table.item(1, 2).text()
            assert table.item(1, 3).text() == "[10, 20]", table.item(1, 3).text()
            assert table.item(1, 4).text() == "Yes", table.item(1, 4).text()
            assert table.item(2, 0) is not None, "second routine row was not rendered"
            assert table.item(2, 4).text() == "No", (
                f"completion cell was {table.item(2, 4).text()!r}; "
                f"rendered routine was {table.item(2, 0).text()!r}"
            )
            empty_path = write_day("tuesday", [])
            table.setItem(1, 0, module["QTableWidgetItem"]("stale"))
            assert display.display("tuesday", table) is True, "empty table failed"
            assert table.item(1, 0).text() == "", table.item(1, 0).text()

            empty_path.write_text(
                json.dumps(
                    {
                        "routines": [
                            {
                                "name": "Missing",
                                "time": "10:00",
                                "duration": 5,
                                "subdurations": None,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                assert display.display("tuesday", table) is None
            assert "progress" in output.getvalue(), output.getvalue()

            write_day(
                "wednesday",
                [
                    {
                        "name": "Uncompleted",
                        "time": "13:00",
                        "duration": 12,
                        "subdurations": [],
                    }
                ],
                [],
            )
            assert display.display("wednesday", table) is True
            assert table.item(1, 4).text() == "No"

        def test_add_routine_form_validation_and_success():
            dialog = module["AddRoutineWindow"]()
            with patch.object(module["QMessageBox"], "critical") as critical:
                assert dialog.startCreation() is None
                assert "choose a day" in critical.call_args.args[2].lower()
                dialog.daySelect.setCurrentIndex(1)
                assert dialog.startCreation() is None
                assert "enter a name" in critical.call_args.args[2].lower()
                dialog.nameEnter.setText("Form Routine")
                dialog.subdurationNeeded.setChecked(True)
                dialog.subdurationEnter.setText("5,no")
                assert dialog.startCreation() is None
                assert "whole numbers" in critical.call_args.args[2].lower()
                dialog.subdurationEnter.setText("4,5")
                assert dialog.startCreation() is None
                assert "add up" in critical.call_args.args[2].lower()

            added = []
            with patch.object(
                module["routine"].add,
                "routine",
                side_effect=lambda *args: added.append(args),
            ), patch.object(module["QMessageBox"], "information"):
                dialog.durationChoose.setValue(9)
                dialog.subdurationEnter.setText("4,5")
                dialog.startCreation()
            assert len(added) == 1, f"expected successful add, got {added!r}"
            assert added[0][0] == "Monday"
            assert added[0][1] == "Form Routine"
            assert added[0][3:] == (9, [4, 5])
            assert not dialog.isVisible()

        def test_add_routine_form_handles_no_subdurations():
            dialog = module["AddRoutineWindow"]()
            dialog.daySelect.setCurrentIndex(1)
            dialog.nameEnter.setText("No Phases")
            added = []
            with patch.object(
                module["routine"].add,
                "routine",
                side_effect=lambda *args: added.append(args),
            ), patch.object(
                module["QMessageBox"], "information"
            ), patch.object(module["QMessageBox"], "critical") as critical:
                assert dialog.startCreation() is None
            assert added == [("Monday", "No Phases", None, 1, None)]
            assert not critical.called

        def test_add_time_form_validation_and_success():
            dialog = module["AddTimeWindow"]()
            with patch.object(module["QMessageBox"], "critical") as critical:
                dialog.addTime()
                assert "choose a day" in critical.call_args.args[2].lower()
                dialog.daySelect.setCurrentIndex(1)
                dialog.addTime()
                assert "enter the name" in critical.call_args.args[2].lower()
            dialog.nameEnter.setText("Time Form")
            calls = []
            with patch.object(
                module["routine"].add,
                "time",
                side_effect=lambda *args: calls.append(args),
            ), patch.object(module["QMessageBox"], "information"):
                dialog.addTime()
            assert len(calls) == 1
            assert calls[0][:2] == ("Monday", "Time Form")

        def test_add_subduration_form_validation_and_success():
            dialog = module["AddSubdurationWindow"]()
            with patch.object(module["QMessageBox"], "critical") as critical:
                dialog.addSubdurations()
                assert "whole numbers" in critical.call_args.args[2].lower()
                dialog.subdurationEnter.setText("3,7")
                dialog.addSubdurations()
                assert "choose a day" in critical.call_args.args[2].lower()
                dialog.daySelect.setCurrentIndex(1)
                dialog.addSubdurations()
                assert "enter the name" in critical.call_args.args[2].lower()
            dialog.nameEnter.setText("Subduration Form")
            calls = []
            with patch.object(
                module["routine"].add,
                "subdurations",
                side_effect=lambda *args: calls.append(args),
            ), patch.object(module["QMessageBox"], "information"):
                dialog.addSubdurations()
            assert calls == [("Monday", "Subduration Form", [3, 7])]

        def test_forms_handle_service_errors_and_edit_success():
            dialog = module["AddRoutineWindow"]()
            dialog.daySelect.setCurrentIndex(1)
            dialog.nameEnter.setText("Rejected Routine")
            with patch.object(
                module["routine"].add,
                "routine",
                side_effect=ValueError("add failed"),
            ), patch.object(module["QMessageBox"], "critical") as critical:
                dialog.startCreation()
                assert "add failed" in critical.call_args.args[2]

            add_time = module["AddTimeWindow"]()
            add_time.daySelect.setCurrentIndex(1)
            add_time.nameEnter.setText("Rejected Time")
            with patch.object(
                module["routine"].add,
                "time",
                side_effect=ValueError("time failed"),
            ), patch.object(module["QMessageBox"], "critical") as critical:
                add_time.addTime()
                assert "time failed" in critical.call_args.args[2]

            add_subdurations = module["AddSubdurationWindow"]()
            add_subdurations.daySelect.setCurrentIndex(1)
            add_subdurations.nameEnter.setText("Rejected Phases")
            add_subdurations.subdurationEnter.setText("2,3")
            with patch.object(
                module["routine"].add,
                "subdurations",
                side_effect=ValueError("phases failed"),
            ), patch.object(module["QMessageBox"], "critical") as critical:
                add_subdurations.addSubdurations()
                assert "phases failed" in critical.call_args.args[2]

            edit_name = module["EditNameWindow"]()
            edit_name.daySelect.setCurrentIndex(1)
            edit_name.nameEnter.setText("Original")
            edit_name.newNameEnter.setText("Renamed")
            with patch.object(
                module["routine"].edit, "name", return_value="renamed"
            ), patch.object(module["QMessageBox"], "information"):
                edit_name.editName()
            assert not edit_name.isVisible()

            edit_time = module["EditTimeWindow"]()
            with patch.object(module["QMessageBox"], "critical") as critical:
                edit_time.editTime()
                assert "choose a day" in critical.call_args.args[2].lower()
                edit_time.daySelect.setCurrentIndex(1)
                edit_time.editTime()
                assert "enter the name" in critical.call_args.args[2].lower()
            edit_time.nameEnter.setText("Rejected Time")
            with patch.object(
                module["routine"].edit,
                "time",
                side_effect=ValueError("edit time failed"),
            ), patch.object(module["QMessageBox"], "critical") as critical:
                edit_time.editTime()
                assert "edit time failed" in critical.call_args.args[2]

            edit_subdurations = module["EditSubdurationsWindow"]()
            edit_subdurations.daySelect.setCurrentIndex(1)
            edit_subdurations.nameEnter.setText("Rejected Phases")
            edit_subdurations.newSubdurationsEnter.setText("2,3")
            with patch.object(
                module["routine"].edit,
                "subdurations",
                side_effect=ValueError("edit phases failed"),
            ), patch.object(module["QMessageBox"], "critical") as critical:
                edit_subdurations.editSubdurations()
                assert "edit phases failed" in critical.call_args.args[2]

            clear_routine = module["ClearRoutineWindow"]()
            clear_routine.daySelect.setCurrentIndex(1)
            clear_routine.nameEnter.setText("Clear Success")
            with patch.object(
                module["routine"].clear, "routine", return_value="cleared"
            ), patch.object(module["QMessageBox"], "information"):
                clear_routine.clearRoutine()
            assert not clear_routine.isVisible()

            clear_time = module["ClearTimeWindow"]()
            clear_time.daySelect.setCurrentIndex(1)
            clear_time.nameEnter.setText("Clear Time Failure")
            with patch.object(
                module["routine"].clear,
                "time",
                side_effect=ValueError("clear time failed"),
            ), patch.object(module["QMessageBox"], "critical") as critical:
                clear_time.clearTime()
                assert "clear time failed" in critical.call_args.args[2]

            clear_subdurations = module["ClearSubdurationsWindow"]()
            clear_subdurations.daySelect.setCurrentIndex(1)
            clear_subdurations.nameEnter.setText("Clear Phases Failure")
            with patch.object(
                module["routine"].clear,
                "subdurations",
                side_effect=ValueError("clear phases failed"),
            ), patch.object(module["QMessageBox"], "critical") as critical:
                clear_subdurations.clearSubdurations()
                assert "clear phases failed" in critical.call_args.args[2]

        def test_edit_and_clear_forms_cover_validation_and_service_errors():
            edit_name = module["EditNameWindow"]()
            with patch.object(module["QMessageBox"], "critical") as critical:
                edit_name.editName()
                assert "choose a day" in critical.call_args.args[2].lower()
                edit_name.daySelect.setCurrentIndex(1)
                edit_name.editName()
                assert "enter the name" in critical.call_args.args[2].lower()
                edit_name.nameEnter.setText("Old")
                edit_name.editName()
                assert "new name" in critical.call_args.args[2].lower()
            edit_name.newNameEnter.setText("New")
            with patch.object(
                module["routine"].edit, "name", side_effect=ValueError("test error")
            ), patch.object(module["QMessageBox"], "critical") as critical:
                edit_name.editName()
                assert "test error" in critical.call_args.args[2]

            edit_time = module["EditTimeWindow"]()
            edit_time.daySelect.setCurrentIndex(1)
            edit_time.nameEnter.setText("Time")
            with patch.object(
                module["routine"].edit, "time", return_value="updated"
            ), patch.object(module["QMessageBox"], "information") as info:
                edit_time.editTime()
                assert "Time" in info.call_args.args[2]

            edit_subdurations = module["EditSubdurationsWindow"]()
            with patch.object(module["QMessageBox"], "critical") as critical:
                edit_subdurations.editSubdurations()
                assert "whole numbers" in critical.call_args.args[2].lower()
                edit_subdurations.newSubdurationsEnter.setText("2,3")
                edit_subdurations.editSubdurations()
                assert "choose a day" in critical.call_args.args[2].lower()
                edit_subdurations.daySelect.setCurrentIndex(1)
                edit_subdurations.editSubdurations()
                assert "enter the name" in critical.call_args.args[2].lower()
            edit_subdurations.nameEnter.setText("Phases")
            with patch.object(
                module["routine"].edit, "subdurations", return_value="updated"
            ), patch.object(module["QMessageBox"], "information"):
                edit_subdurations.editSubdurations()

            clear_routine = module["ClearRoutineWindow"]()
            clear_time = module["ClearTimeWindow"]()
            clear_subdurations = module["ClearSubdurationsWindow"]()
            for dialog, action in (
                (clear_routine, "clearRoutine"),
                (clear_time, "clearTime"),
                (clear_subdurations, "clearSubdurations"),
            ):
                method = getattr(dialog, action)
                with patch.object(module["QMessageBox"], "critical") as critical:
                    method()
                    assert "choose a day" in critical.call_args.args[2].lower()
                    dialog.daySelect.setCurrentIndex(1)
                    method()
                    assert "enter the name" in critical.call_args.args[2].lower()
                dialog.nameEnter.setText("Clear Me")
            with patch.object(
                module["routine"].clear, "routine", side_effect=ValueError("missing")
            ), patch.object(module["QMessageBox"], "critical") as critical:
                clear_routine.clearRoutine()
                assert "missing" in critical.call_args.args[2]
            with patch.object(
                module["routine"].clear, "time", return_value="cleared"
            ), patch.object(module["QMessageBox"], "information") as info:
                clear_time.clearTime()
                assert "removed" in info.call_args.args[2]
            with patch.object(
                module["routine"].clear, "subdurations", return_value="cleared"
            ), patch.object(module["QMessageBox"], "information"):
                clear_subdurations.clearSubdurations()

        def test_window_navigation_and_statistics_window():
            navigation = (
                ("AddRoutineWindow", "AddSomethingWindow", "addingwindow"),
                ("AddTimeWindow", "AddSomethingWindow", None),
                ("AddSubdurationWindow", "AddSomethingWindow", None),
                ("EditNameWindow", "EditSomethingWindow", "editSomethingWindow"),
                ("EditTimeWindow", "EditSomethingWindow", "editSomethingWindow"),
                ("EditSubdurationsWindow", "EditSomethingWindow", "editSomethingWindow"),
                ("ClearRoutineWindow", "ClearSomethingWindow", "clearSomethingWindow"),
                ("ClearTimeWindow", "ClearSomethingWindow", "clearSomethingWindow"),
                ("ClearSubdurationsWindow", "ClearSomethingWindow", "clearSomethingWindow"),
            )
            for source, target, attribute in navigation:
                dialog = module[source]()
                class FakeWindow:
                    def __init__(self):
                        self.shown = False

                    def show(self):
                        self.shown = True

                fake = FakeWindow()
                with patch.dict(module, {target: lambda: fake}):
                    dialog.cancelPressed()
                if attribute is not None:
                    assert getattr(dialog, attribute) is fake
                assert fake.shown

            for menu_name, actions in (
                ("EditSomethingWindow", ("nameEdit", "timeEdit", "subdurationsEdit")),
                (
                    "ClearSomethingWindow",
                    ("routineClear", "timeClear", "subdurationsClear"),
                ),
            ):
                menu = module[menu_name]()
                for action in actions:
                    target = (
                        "EditNameWindow"
                        if action == "nameEdit"
                        else "EditTimeWindow"
                        if action == "timeEdit"
                        else "EditSubdurationsWindow"
                        if action == "subdurationsEdit"
                        else "ClearRoutineWindow"
                        if action == "routineClear"
                        else "ClearTimeWindow"
                        if action == "timeClear"
                        else "ClearSubdurationsWindow"
                    )
                    fake = FakeWindow()
                    attribute = {
                        "nameEdit": "editNameWindow",
                        "timeEdit": "editTimeWindow",
                        "subdurationsEdit": "editSubdurationsWindow",
                        "routineClear": "clearRoutineWindow",
                        "timeClear": "clearTimeWindow",
                        "subdurationsClear": "clearSubdurationsWindow",
                    }[action]
                    with patch.dict(module, {target: lambda: fake}):
                        getattr(menu, action)()
                    assert getattr(menu, attribute) is fake
                    assert fake.shown

            statistics = module["StatisticsWindow"]()
            assert statistics.windowTitle() == "Statistics"
            invalid_statistics = Path(temp_dir) / "missing_statistics.json"
            invalid_statistics.write_text("{}", encoding="utf-8")
            with patch.dict(module, {"statistics_path": invalid_statistics}):
                with patch.object(module["QMessageBox"], "critical") as critical:
                    module["StatisticsWindow"]()
                    assert critical.call_args.args[1] == "Statistics error"

        def test_add_something_menu_button_routes():
            menu = module["AddSomethingWindow"]()
            for button_name, target, attribute in (
                ("Add a Routine", "AddRoutineWindow", "RoutineWindow"),
                ("Add a Time", "AddTimeWindow", "TimeWindow"),
                ("Add Subdurations", "AddSubdurationWindow", "SubdurWindow"),
            ):
                class FakeWindow:
                    def __init__(self):
                        self.shown = False

                    def show(self):
                        self.shown = True

                fake = FakeWindow()
                with patch.dict(module, {target: lambda: fake}):
                    next(
                        button
                        for button in menu.findChildren(module["QPushButton"])
                        if button.text() == button_name
                    ).click()
                assert getattr(menu, attribute) is fake
                assert fake.shown
            menu.cancelButton.click()
            assert not menu.isVisible()

        def test_add_form_state_toggles_and_tracker_day_buttons():
            add_dialog = module["AddRoutineWindow"]()
            add_dialog.timeNeeded.setChecked(True)
            assert add_dialog.timeSelect.isEnabled()
            add_dialog.timeNeeded.setChecked(False)
            assert not add_dialog.timeSelect.isEnabled()
            add_dialog.subdurationNeeded.setChecked(True)
            assert add_dialog.subdurationEnter.isEnabled()
            add_dialog.subdurationNeeded.setChecked(False)
            assert not add_dialog.subdurationEnter.isEnabled()

            tracker = module["Tracker"]()
            viewed_days = []
            with patch.object(
                module["routine"].table,
                "display",
                side_effect=lambda day, table: viewed_days.append(day) or True,
            ):
                for number, method in enumerate(
                    (
                        "viewMonday",
                        "viewTuesday",
                        "viewWednesday",
                        "viewThursday",
                        "viewFriday",
                        "viewSaturday",
                        "viewSunday",
                    ),
                    start=1,
                ):
                    getattr(tracker, method)()
                    assert tracker.selectedDay == (
                        "monday",
                        "tuesday",
                        "wednesday",
                        "thursday",
                        "friday",
                        "saturday",
                        "sunday",
                    )[number - 1]
                assert viewed_days == list(range(1, 8))
            with patch.object(module["routine"].table, "display", return_value=False):
                with patch.object(module["QMessageBox"], "critical") as critical:
                    for method in (
                        "viewMonday",
                        "viewTuesday",
                        "viewWednesday",
                        "viewThursday",
                        "viewFriday",
                        "viewSaturday",
                        "viewSunday",
                    ):
                        getattr(tracker, method)()
                    assert critical.call_count == 7
            with patch.dict(
                module,
                {"StatisticsWindow": lambda: type("FakeStats", (), {"show": lambda self: None})()},
            ):
                tracker.displayStatistics()
                assert tracker.statisticsWindow is not None
            tracker.close()
            add_dialog.close()

        def test_tracker_manage_buttons_open_their_menus():
            tracker = module["Tracker"]()
            cases = (
                ("Add something...", "AddSomethingWindow", "addingWindow"),
                ("Edit something...", "EditSomethingWindow", "editingWindow"),
                ("Clear something...", "ClearSomethingWindow", "clearingWindow"),
            )
            for label, target, attribute in cases:
                class FakeWindow:
                    def __init__(self):
                        self.shown = False

                    def show(self):
                        self.shown = True

                fake = FakeWindow()
                with patch.dict(module, {target: lambda: fake}):
                    next(
                        button
                        for button in tracker.findChildren(module["QPushButton"])
                        if button.text() == label
                    ).click()
                assert getattr(tracker, attribute) is fake
                assert fake.shown
            tracker.close()

        def test_tracker_selected_rows_and_play_clicked_paths():
            tracker = module["Tracker"]()
            tracker.weekViewer.selectRow(0)
            tracker.selected()
            assert not tracker.PlayButton.isEnabled()
            tracker.weekViewer.selectRow(1)
            tracker.selected()
            assert tracker.PlayButton.isEnabled()
            tracker.weekViewer.clearSelection()
            tracker.selected()
            assert not tracker.PlayButton.isEnabled()
            tracker.weekViewer.setSelectionBehavior(
                module["QAbstractItemView"].SelectionBehavior.SelectItems
            )
            tracker.weekViewer.setItem(1, 1, module["QTableWidgetItem"]("cell"))
            tracker.weekViewer.item(1, 1).setSelected(True)
            tracker.selected()
            assert tracker.PlayButton.isEnabled()
            tracker.weekViewer.clearSelection()
            tracker.weekViewer.item(0, 0).setSelected(True)
            tracker.selected()
            assert not tracker.PlayButton.isEnabled()
            tracker.weekViewer.clearSelection()

            with patch.object(module["QMessageBox"], "critical") as critical:
                tracker.PlayClicked()
                assert "Select a day" in critical.call_args.args[1]

            tracker.selectedDay = "monday"
            tracker.selected_row = 1
            tracker.weekViewer.setItem(1, 0, module["QTableWidgetItem"]("Play Me"))
            write_day(
                "monday",
                [{"name": "Play Me", "duration": 1, "subdurations": None}],
            )
            fake_boxes = []

            class FakePlayBox:
                def __init__(self):
                    self.started = None
                    fake_boxes.append(self)

                def setWindowTitle(self, title):
                    self.title = title

                def show(self):
                    self.visible = True

                def start(self, durations, routine_name, selected_day):
                    self.started = (durations, routine_name, selected_day)

            with patch.object(module["QMessageBox"], "question", return_value=16384):
                with patch.dict(module, {"PlayBox": FakePlayBox}):
                    tracker.PlayClicked()
            assert fake_boxes[-1].started == ([1], "Play Me", "monday")
            assert fake_boxes[-1].title == "Playing routine Play Me"

            write_day(
                "monday",
                [{"name": "Play Me", "duration": 3, "subdurations": "1, 2"}],
            )
            with patch.object(module["QMessageBox"], "question", return_value=16384):
                with patch.dict(module, {"PlayBox": FakePlayBox}):
                    tracker.PlayClicked()
            assert fake_boxes[-1].started == ([1, 2], "Play Me", "monday")

            with patch.object(module["QMessageBox"], "question", return_value=0):
                assert tracker.PlayClicked() is None
            with patch.object(module["QMessageBox"], "question", return_value=16384):
                with patch.object(module["QMessageBox"], "critical") as critical:
                    write_day(
                        "monday",
                        [{"name": "Play Me", "duration": None, "subdurations": None}],
                    )
                    tracker.PlayClicked()
                    assert critical.call_args.args[1] == "No duration"
                    write_day(
                        "monday",
                        [{"name": "Play Me", "duration": "bad", "subdurations": None}],
                    )
                    tracker.PlayClicked()
                    assert critical.call_args.args[1] == "Invalid duration"
                    write_day(
                        "monday",
                        [
                            {
                                "name": "Play Me",
                                "duration": 3,
                                "subdurations": "invalid",
                            }
                        ],
                    )
                    tracker.PlayClicked()
                    assert critical.call_args.args[1] == "Invalid duration"
                    write_day("monday", [])
                    tracker.PlayClicked()
                    assert critical.call_args.args[1] == "Routine not found"
                with patch.object(module["QMessageBox"], "information") as info:
                    write_day(
                        "monday",
                        [{"name": "Play Me", "duration": 1, "subdurations": None}],
                        ["completed Play Me"],
                    )
                    tracker.PlayClicked()
                    assert info.call_args.args[1] == "Already finished"
            tracker.close()

        tests = [
            ("routine/statistics files created", test_routine_files_created),
            ("routine_progress._normalize_day", test_progress_normalize_day),
            ("routine_progress.__init__", test_progress_init),
            ("routine_progress.get_current_routines", test_progress_get_current_routines),
            ("routine_adder._normalize_day", test_adder_normalize_day),
            ("routine_adder._load_data", test_adder_load_data),
            ("routine_adder._save_data", test_adder_save_data),
            ("routine_adder.routine", test_adder_routine),
            ("routine_adder._set_field", test_adder_set_field),
            ("routine_adder.time", test_adder_time),
            ("routine_adder.duration", test_adder_duration),
            ("routine_adder.subdurations", test_adder_subdurations),
            ("routine_progress.complete", test_progress_complete),
            ("routine_progress missing routine", test_progress_complete_missing_routine),
            ("routine_progress duplicate completion", test_progress_complete_duplicate),
            ("routine_clearer._normalize_day", test_clearer_normalize_day),
            ("routine_clearer._load_data", test_clearer_load_data),
            ("routine_clearer._save_data", test_clearer_save_data),
            ("routine_edit._normalize_day", test_edit_normalize_day),
            ("routine_edit._load_data", test_edit_load_data),
            ("routine_edit._save_data", test_edit_save_data),
            ("routine_edit._edit_name", test_edit_name_internal),
            ("routine_edit._edit_field", test_edit_field_internal),
            ("routine_edit.name", test_edit_name),
            ("routine_edit.time", test_edit_time),
            ("routine_edit.subdurations", test_edit_subdurations),
            ("routine_clearer._clear_routine", test_clearer_clear_routine_internal),
            ("routine_clearer._clear_field", test_clearer_clear_field_internal),
            ("routine_clearer.time", test_clearer_time),
            ("routine_clearer.subdurations", test_clearer_subdurations),
            ("routine_clearer.routine", test_clearer_routine),
            ("routine_editor.__init__", test_editor_init),
            ("PlayBox timer sequence", test_playbox_timer_sequence),
            ("PlayBox reset, next, and empty durations", test_playbox_reset_next_and_empty_durations),
            ("PlayBox completion error handling", test_playbox_reports_completion_errors),
            ("all day normalizers and invalid day numbers", test_all_day_normalizers_and_invalid_numbers),
            ("routine_adder validation failures", test_adder_invalid_fields_and_subduration_validation),
            ("routine_edit validation failures", test_editor_rejects_missing_values_and_invalid_subdurations),
            ("routine_clearer missing routines and fields", test_clearer_rejects_missing_routines_and_empty_fields),
            ("table_display populated and empty data", test_table_display_populated_empty_and_missing_progress),
            ("initialize preserves existing routine data", test_initialize_is_idempotent_for_existing_routines),
            ("initialize statistics and progress rollover", test_initialize_rolls_over_statistics_and_progress),
            ("initialize reports file creation errors", test_initialize_reports_each_creation_error),
            ("AddRoutineWindow validation and success", test_add_routine_form_validation_and_success),
            ("AddRoutineWindow optional subdurations", test_add_routine_form_handles_no_subdurations),
            ("AddTimeWindow validation and success", test_add_time_form_validation_and_success),
            ("AddSubdurationWindow validation and success", test_add_subduration_form_validation_and_success),
            ("GUI service errors and edit success", test_forms_handle_service_errors_and_edit_success),
            ("edit and clear form branches", test_edit_and_clear_forms_cover_validation_and_service_errors),
            ("window navigation and statistics", test_window_navigation_and_statistics_window),
            ("AddSomethingWindow button routes", test_add_something_menu_button_routes),
            ("form state toggles and Tracker day buttons", test_add_form_state_toggles_and_tracker_day_buttons),
            ("Tracker management button routes", test_tracker_manage_buttons_open_their_menus),
            ("Tracker selection and play branches", test_tracker_selected_rows_and_play_clicked_paths),
        ]

        for name, callback in tests:
            check(name, callback)

        window = module.get("window")
        app = module.get("app")
        if window is not None and app is not None:
            window.close()
            app.processEvents()
            app.quit()

    if temp_dir_path.exists():
        all_tests_passed = False
        test_results.append(("temporary test files cleanup", False, "directory remains"))
        print("\033[91mFAIL temporary test files cleanup: directory remains\033[0m")
    else:
        test_results.append(("temporary test files cleanup", True, None))
        print("\033[92mPASS temporary test files cleanup\033[0m")

    print_test_report(test_results)
    if all_tests_passed:
        print("All automated tests passed!")
    else:
        print("One or more automated tests failed. Check the console output for details.")
        print(f"Report an issue: {ISSUES_URL}")
        raise SystemExit(1)


if __name__ == "__main__":
    run_tests()
