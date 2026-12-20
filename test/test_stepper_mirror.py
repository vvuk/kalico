"""Tests for the stepper step_pin_mirror and dir_pin_mirror options"""

import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).parent.parent
BASE_CONFIG = ROOT / "test" / "klippy" / "stepper_mirror.cfg"


@pytest.fixture
def run_klippy(request, tmp_path):
    dict_path = pathlib.Path.cwd() / request.config.getoption("dictdir")

    def run(config_text, dictionaries):
        config_file = tmp_path / "printer.cfg"
        config_file.write_text(config_text)
        gcode_file = tmp_path / "test.gcode"
        gcode_file.write_text("G28\nG1 X10 Y10 Z5\nG1 X2 Y2 Z1\n")
        output_file = tmp_path / "test.output"
        args = [sys.executable, "-m", "klippy", str(config_file)]
        args.extend(["-i", str(gcode_file), "-o", str(output_file)])
        for i, df in enumerate(dictionaries):
            if i:
                mcu, df = df.split("=", 1)
                args.extend(["-d", "%s=%s" % (mcu, dict_path / df)])
            else:
                args.extend(["-d", str(dict_path / df)])
        res = subprocess.run(
            args, cwd=ROOT, text=True, capture_output=True, check=False
        )
        return res, output_file, dict_path

    return run


def _replace(text, old, new):
    assert old in text
    return text.replace(old, new, 1)


def test_mirror_config_commands(run_klippy):
    res, output_file, dict_path = run_klippy(
        BASE_CONFIG.read_text(), ["stm32h750-mirror.dict"]
    )
    assert res.returncode == 0, res.stdout + res.stderr
    dump = subprocess.run(
        [
            sys.executable,
            "-m",
            "klippy.parsedump",
            str(dict_path / "stm32h750-mirror.dict"),
            str(output_file),
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=True,
    ).stdout
    oids = {}
    mirrors = []
    for line in dump.splitlines():
        parts = dict(p.split("=", 1) for p in line.split()[1:] if "=" in p)
        if line.startswith("config_stepper "):
            oids[parts["oid"]] = parts["step_pin"]
        elif line.startswith("config_stepper_mirror "):
            mirrors.append(
                (
                    oids[parts["oid"]],
                    parts["is_dir"],
                    parts["pin"],
                    parts["invert"],
                )
            )
    assert sorted(mirrors) == sorted(
        [
            # stepper_x: cross-port step mirror, same-port dir mirror
            ("PE1", "0", "PA10", "0"),
            ("PE1", "1", "PD10", "0"),
            # stepper_y: both mirrors on the same port
            ("PD3", "0", "PD8", "0"),
            ("PD3", "1", "PD9", "0"),
            # stepper_z: inverted dir mirror
            ("PA5", "0", "PA8", "0"),
            ("PA5", "1", "PA9", "1"),
            # stepper_z1: only a dir mirror
            ("PB0", "1", "PC9", "0"),
            # extruder and manual_stepper
            ("PB3", "0", "PB7", "0"),
            ("PE2", "0", "PB8", "0"),
            ("PE2", "1", "PE5", "0"),
        ]
    )


def test_mirror_requires_mcu_support(run_klippy):
    res, _, _ = run_klippy(BASE_CONFIG.read_text(), ["stm32h743.dict"])
    assert res.returncode != 0
    assert "does not support them" in res.stdout + res.stderr


def test_no_mirror_works_without_mcu_support(run_klippy):
    text = BASE_CONFIG.read_text()
    text = "\n".join(
        line for line in text.splitlines() if "_pin_mirror:" not in line
    )
    res, _, _ = run_klippy(text, ["stm32h743.dict"])
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.parametrize(
    "old,new,message",
    [
        # Mirror pin used elsewhere in the config
        (
            "step_pin_mirror: PD8",
            "step_pin_mirror: PD4",
            "pin PD4 used multiple times in config",
        ),
        # Mirror pin is the stepper's own pin
        (
            "dir_pin_mirror: PD9",
            "dir_pin_mirror: PD2",
            "pin PD2 used multiple times in config",
        ),
        # Pullups are not accepted on an output
        (
            "step_pin_mirror: PD8",
            "step_pin_mirror: ^PD8",
            "Invalid pin description",
        ),
        # Mirror on another mcu
        (
            "step_pin_mirror: PD8",
            "step_pin_mirror: aux:PD8",
            "step_pin_mirror must be on same mcu as step pin",
        ),
    ],
)
def test_mirror_config_errors(run_klippy, old, new, message):
    text = _replace(BASE_CONFIG.read_text(), old, new)
    text += "\n[mcu aux]\nserial: /dev/ttyACM1\n"
    res, _, _ = run_klippy(
        text, ["stm32h750-mirror.dict", "aux=stm32h750-mirror.dict"]
    )
    assert res.returncode != 0
    assert message in res.stdout + res.stderr
