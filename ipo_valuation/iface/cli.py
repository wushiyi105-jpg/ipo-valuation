"""Typer command line for ipo_valuation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from ipo_valuation import __version__
from ipo_valuation.domain.analysis import CaseValidationError
from ipo_valuation.domain.engine import (
    ConfirmError,
    build_draft,
    confirm_bundle,
    export_json,
    export_markdown,
    load_case,
    load_memo_bundle,
    make_memo_bundle,
    run_agent_memo,
)
from ipo_valuation.domain.model import (
    ModelCallError,
    ModelConfigError,
    ModelOutputError,
    model_config,
    run_model,
)
from ipo_valuation.domain.plan import PlanError
from ipo_valuation.domain.store import MemoStore

app = typer.Typer(help="打新估值：一级市场(打新)视角，区别于二级盯盘")
console = Console()


@app.command()
def intake(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
) -> None:
    """Validate a case and write hard facts plus risk candidates."""
    try:
        draft = build_draft(load_case(input_path))
    except (CaseValidationError, json.JSONDecodeError, OSError) as exc:
        console.print(f"[red]输入无效：{exc}[/red]")
        raise typer.Exit(2) from exc
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(export_json(draft), encoding="utf-8")
    console.print(
        f"[green]已写出硬事实：{out}；风险候选 {draft['risk_count']} 项，"
        f"关键 {len(draft['critical_risk_ids'])} 项[/green]"
    )


@app.command()
def memo(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
) -> None:
    """Run the configured runtime model and write an unconfirmed memo bundle."""
    try:
        case = load_case(input_path)
        draft = build_draft(case)
        model_memo, model_run = run_model(draft)
        bundle = make_memo_bundle(case, model_memo, model_run)
    except ModelConfigError as exc:
        console.print(f"[red]模型未配置：{exc}[/red]")
        raise typer.Exit(3) from exc
    except (
        CaseValidationError,
        ModelCallError,
        ModelOutputError,
        json.JSONDecodeError,
        OSError,
    ) as exc:
        console.print(f"[red]备忘录生成失败：{exc}[/red]")
        raise typer.Exit(5) from exc
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(export_json(bundle), encoding="utf-8")
    console.print(
        f"[green]已写出待确认备忘录：{out}；run={model_run['run_id']}；"
        f"输出 SHA={model_run['output_sha256']}[/green]"
    )


@app.command()
def agent(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
) -> None:
    """Run the model through the tool-or-final plan, then write a candidate memo."""
    try:
        bundle = run_agent_memo(load_case(input_path))
    except ModelConfigError as exc:
        console.print(f"[red]模型未配置：{exc}[/red]")
        raise typer.Exit(3) from exc
    except (
        CaseValidationError,
        ModelCallError,
        ModelOutputError,
        PlanError,
        json.JSONDecodeError,
        OSError,
    ) as exc:
        console.print(f"[red]规划执行失败：{exc}[/red]")
        raise typer.Exit(5) from exc
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(export_json(bundle), encoding="utf-8")
    console.print(
        f"[green]已写出候选：{out}；步数 {bundle['plan']['summary']['step_count']}；"
        f"工具调用 {bundle['plan']['summary']['tool_calls']}；"
        f"输出 SHA={bundle['model_output_sha256']}[/green]"
    )


@app.command()
def confirm(
    memo_file: Annotated[Path, typer.Option("--memo", "-m", exists=True, dir_okay=False)],
) -> None:
    """Revalidate and persist an unconfirmed memo bundle."""
    try:
        record = confirm_bundle(load_memo_bundle(memo_file), MemoStore())
    except (
        ConfirmError,
        CaseValidationError,
        ModelOutputError,
        json.JSONDecodeError,
        OSError,
    ) as exc:
        console.print(f"[red]确认失败：{exc}[/red]")
        raise typer.Exit(4) from exc
    console.print(f"[green]已确认：memo_id={record['memo_id']}；status={record['status']}[/green]")


@app.command()
def show(
    memo_id: Annotated[str, typer.Option("--memo-id")],
) -> None:
    """Print a confirmed memo as JSON."""
    record = MemoStore().get(memo_id)
    if not record:
        console.print(f"[red]未找到备忘录：{memo_id}[/red]")
        raise typer.Exit(4)
    typer.echo(json.dumps(record, ensure_ascii=False, indent=2))


@app.command()
def export(
    memo_id: Annotated[str, typer.Option("--memo-id")],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
    fmt: Annotated[str, typer.Option("--format", "-f", help="json 或 md")] = "md",
) -> None:
    """Export a confirmed memo as JSON or Markdown."""
    record = MemoStore().get(memo_id)
    if not record:
        console.print(f"[red]未找到备忘录：{memo_id}[/red]")
        raise typer.Exit(4)
    if fmt not in {"json", "md"}:
        console.print("[red]--format 只能是 json 或 md[/red]")
        raise typer.Exit(2)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        export_json(record) if fmt == "json" else export_markdown(record), encoding="utf-8"
    )
    console.print(f"[green]已导出：{out}[/green]")


@app.command()
def doctor() -> None:
    """Report package, sample and runtime model configuration."""
    sample = Path(__file__).resolve().parents[2] / "examples" / "ipo-valuation-case.json"
    console.print(f"package=ipo_valuation version={__version__}")
    console.print(f"sample={'ok' if sample.exists() else 'missing'} path={sample}")
    try:
        config = model_config()
    except ModelConfigError:
        console.print("model=absent（未配置 LLM_BASE_URL / LLM_MODEL）")
    else:
        console.print(f"model=configured host={config['base_url']} model={config['model']}")
    if not sample.exists():
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
