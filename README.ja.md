# SDD Workflow

SDD Workflow は仕様駆動開発向けの 12 個の独立した Skill と、[再開可能な 5 つのワークフロー](docs/workflows/scenarios.md)を提供します。
エンジンは進捗を保存し、コーディングエージェント（Harness）が Skill を実行して結果を返します。

`uv` と Git を用意し、このリポジトリの検証済みコミットまたはタグから導入します。

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

Harness でプロジェクトを開き、`sdd-init` を実行します。
Core は `.sdd/` に配置され、リポジトリルートの `AGENTS.md` が初期化または更新され、
Harness の規約に従って Skill が公開されます。
コマンドを `PATH` に追加する必要はありません。

[クイックスタート](docs/quickstart.md) · [English](README.md) · [简体中文](README.zh-CN.md) · [한국어](README.ko.md)
