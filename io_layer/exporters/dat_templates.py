"""Standard auto-detected .dat template generator for copying/pasting data from other software."""

from __future__ import annotations

from pathlib import Path
import numpy as np


def _fmt_rows(arr: np.ndarray) -> str:
    return "\n".join("\t".join(f"{v:.8g}" for v in row) for row in arr) + "\n"


def _pzm_single_template() -> str:
    t = np.linspace(0.0, 0.01, 41)
    x = 2.0 * np.pi * 100.0 * t
    v = 800.0 * np.sin(x)
    p = 5.6 * np.sin(x)
    d = -2.4 * (p * 0.01) ** 2 * 8000.0
    i = np.gradient(p * 0.01, t) * 7.069e-6
    return (
        "# 铁电压电解耦分析工作台 标准单圈 PZM 模板（可直接从 Excel / Origin 复制粘贴数据替换下方数值行）\n"
        "# 说明：1) 以 # 开头的注释行会自动忽略；2) 数据列支持 Tab 或英文逗号分隔；\n"
        "#       3) 请保留 TfaModule 与列名行，按方括号内单位填写（Thickness 用 nm，8 μm = 8000）。\n"
        "TfaModule: PZM\n"
        "SampleName: MySample-PZM\n"
        "Thickness [nm]: 8000\n"
        "Area [mm2]: 7.069\n"
        "Hysteresis Frequency [Hz]: 100\n"
        "Hysteresis Amplitude [V]: 800\n"
        "SingleLoop: YES\n"
        "Measurement Status: 0\n"
        "Time [s]\tV+ [V]\tP1 [uC/cm2]\tD1 [nm]\tI1 [A]\n"
        + _fmt_rows(np.c_[t, v, p, d, i])
    )


def _pm_ydpu_template() -> str:
    z = np.linspace(0.0, 1.0, 21)
    t = z * 0.001
    f = np.clip(np.minimum(z, 1.0 - z) * 5.0, 0.0, 1.0)
    step = (1.0 + np.tanh((z - 0.3) * 12.0)) / 2.0
    step = (step - step[0]) / (step[-1] - step[0])
    A = 7.069e-6
    cols = []
    for sym, sign, amp in (("Y", -1, -11.6), ("D", -1, 0.0), ("P", 1, 12.0), ("U", 1, 0.0)):
        pol = sign * 1.2 * f + amp * step
        cols.extend([t, sign * 800.0 * f, A * np.gradient(pol * 0.01, t), pol])
    hdr_cols = "\t".join(["Time [s]\tV [V]\tI [A]\tP [uC/cm2]"] * 4)
    return (
        "# 铁电压电解耦分析工作台 标准 PM 脉冲模板（支持 YDPU 或 XUNDP；每个脉冲占 4 列：Time, V, I, P）\n"
        "# 若改用 XUNDP（5 个脉冲），将 Pulse Sequence 改为 XUNDP 并将 4 列标题重复 5 次即可。\n"
        "TfaModule: PM\n"
        "SampleName: MySample-YDPU\n"
        "Thickness [nm]: 8000\n"
        "Area [mm2]: 7.069\n"
        "Pulse Sequence: YDPU\n"
        "Pund Amplitude [V]: 800\n"
        "Measurement Status: 0\n"
        + hdr_cols
        + "\n"
        + _fmt_rows(np.column_stack(cols))
    )


def _lm_template() -> str:
    v = np.array([0, 100, 200, 300, 400, 500, 600, 700, 800], dtype=float)
    A = 7.069e-6
    j = v / (80e9 * A) * 100.0  # uA/cm2 for R_dc = 80 GOhm
    rng = np.ones_like(v)
    st = np.zeros_like(v)
    return (
        "# 铁电压电解耦分析工作台 标准 LM 直流漏电流模板（列顺序：V, J_leak, J_median, Range, Status）\n"
        "# 若其他软件没有中位电流列，可把第 2 列 J_leak 复制到第 3 列；Range 填 1，Status 填 0。\n"
        "TfaModule: LM\n"
        "SampleName: MySample-LM\n"
        "Thickness [nm]: 8000\n"
        "Area [mm2]: 7.069\n"
        "Measurement Status: 0\n"
        "Voltage [V]\tLeakage Current Density [uA/cm2]\tMedian Current Density [uA/cm2]\tCurrent Range [1]\tMeasurement Status [1]\n"
        + _fmt_rows(np.c_[v, j, j, rng, st])
    )


def _cvm_template() -> str:
    b = np.linspace(-20.0, 20.0, 9)
    c = np.full_like(b, 8.8541878128e-12 * 16.0 * 7.069e-6 / 8e-6)
    tand = np.full_like(b, 0.025)
    d33 = np.full_like(b, -0.0375)  # nm/V (= -37.5 pm/V)
    phi = np.full_like(b, 180.0)
    return (
        "# 铁电压电解耦分析工作台 标准 CVM 介电/压电摘要与偏置表模板\n"
        "# 注意：d33av 与 Bias 表中 d33 单位为 nm/V（例如 -37.5 pm/V 请填 -0.0375）。\n"
        "TfaModule: CVM\n"
        "SampleName: MySample-CVM\n"
        "Thickness [nm]: 8000\n"
        "Area [mm2]: 7.069\n"
        "Measurement Status: 0\n"
        "EpsAv [1]: 16.0\n"
        "TanDav [1]: 0.025\n"
        "d33av [nm/V]: -0.0375\n"
        "Bias [V]\tC [F]\ttan(delta)\td33 [nm/V]\tphi33\n"
        + _fmt_rows(np.c_[b, c, tand, d33, phi])
    )


def _readme_text() -> str:
    return (
        "铁电压电解耦分析工作台 标准 .dat 导入模板使用说明\n"
        "========================================\n\n"
        "本目录包含 4 份开箱即可导入铁电压电解耦分析工作台的标准 .dat 模板（内含合成示例数据）：\n"
        "  1. template_PZM_single.dat  —— 单圈电滞与应变（PZM）\n"
        "  2. template_PM_YDPU.dat     —— 脉冲极化（PM，默认 YDPU，可改为 XUNDP）\n"
        "  3. template_LM.dat          —— 直流漏电流（LM）\n"
        "  4. template_CVM.dat         —— 介电与小信号压电（CVM）\n\n"
        "使用步骤（从 Excel / Origin / 其他仪器软件复制粘贴）：\n"
        "  1. 复制对应模板文件并重命名（如 02-PZM.dat）。\n"
        "  2. 用记事本或 VS Code 打开，修改表头中的 SampleName、Thickness [nm]、Area [mm2] 等参数。\n"
        "     注意：Thickness 单位是 nm（例如 8 μm 填 8000，10 μm 填 10000）。\n"
        "  3. 保留 TfaModule 行和列名行，将其他软件的数据列直接复制粘贴替换下方数字行。\n"
        "     数据行同时支持 Tab（Excel 默认复制）和英文逗号分隔，以 # 开头的说明行会自动忽略。\n"
        "  4. 保存后直接拖入铁电压电解耦分析工作台窗口或点击“导入数据”，软件会自动识别对应模块并换算为 SI 单位。\n"
    )


def write_dat_templates(target_dir: Path | str) -> list[Path]:
    """Write all 4 standard .dat templates and README to target_dir."""
    out_dir = Path(target_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "template_PZM_single.dat": _pzm_single_template(),
        "template_PM_YDPU.dat": _pm_ydpu_template(),
        "template_LM.dat": _lm_template(),
        "template_CVM.dat": _cvm_template(),
        "README_模板使用说明.txt": _readme_text(),
    }
    written: list[Path] = []
    for name, content in files.items():
        fp = out_dir / name
        fp.write_text(content, encoding="utf-8")
        written.append(fp)
    return written
