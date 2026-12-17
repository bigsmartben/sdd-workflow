# SDD Workflow

SDD Workflow는 명세 기반 개발을 위한 독립적인 Skill 12개와 [재개 가능한 워크플로 6개](docs/workflows/scenarios.md)를 제공합니다.
엔진은 진행 상태를 저장하며, 코딩 에이전트(Harness)가 Skill을 실행하고 결과를 반환합니다.

`uv`와 Git을 준비하고, 이 저장소에서 검증된 커밋 또는 태그를 사용하여 설치합니다.

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

Harness에서 프로젝트를 열고 `sdd-init`을 실행합니다. Core 파일은 `.sdd/`에
설치되고 저장소 루트의 `AGENTS.md`가 초기화되거나 업데이트되며, Skill은
Harness의 규칙에 따라 등록됩니다. `PATH`에 명령을 추가할 필요가 없습니다.

[빠른 시작](docs/quickstart.md) · [English](README.md) · [简体中文](README.zh-CN.md) · [日本語](README.ja.md)
