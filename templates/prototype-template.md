<!--
  Filled by __SDD_COMMAND_SPECIFY__. Omit the file for NOT_APPLICABLE.
  Deliver standalone HTML without a Markdown fence. Replace every bracketed
  placeholder and sample anchor. Remove all authoring comments, including this one.

  Build a complete, high-fidelity product experience using the design basis
  in contract.json. Replace all sample styles, layout assumptions, placeholder
  content and illustrative controls with the intended product design.
  Preserve existing product conventions unless the specification explicitly
  requires a change. Set the document language and localize product copy,
  accessible names and feedback for the specified locale.

  Deliver only the intended product interface. Remove authoring guidance,
  review annotations, walkthroughs, sample selectors, scenario controls,
  debugging aids, requirement labels and all other non-product content.
  Apply this restriction to visible content, accessible descriptions,
  tooltips, document titles and hidden instructional material. Keep the
  product's own help, validation, permission messages and recovery options.

  The completed prototype establishes the visual and behavioral reference
  for engineering delivery. Its appearance, content, interaction details,
  responsive behavior and meaningful states must be sufficiently precise
  to guide implementation and support objective comparison. Check the
  rendered result at every declared viewport, including keyboard and focus
  behavior. Inspect the actual result of every scoped action.
-->
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>[PRODUCT TITLE]</title>
  <style>
    :root {
      color-scheme: light;
      --background: #f7f8fa;
      --surface: #ffffff;
      --text: #1f2328;
      --muted: #59636e;
      --border: #d0d7de;
      --primary: #0969da;
      --danger: #cf222e;
      --warning: #9a6700;
      --success: #1a7f37;
      --radius: 0.5rem;
      --space: 1rem;
      font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }

    * {
      box-sizing: border-box;
    }

    body {
      margin: 0;
      color: var(--text);
      background: var(--background);
      line-height: 1.5;
    }

    button,
    input,
    select,
    textarea {
      font: inherit;
    }

    button,
    [role="button"] {
      cursor: pointer;
    }

    :focus-visible {
      outline: 3px solid color-mix(in srgb, var(--primary) 30%, transparent);
      outline-offset: 2px;
    }

    .prototype-shell {
      min-height: 100vh;
    }

    .prototype-frame {
      width: min(100%, 80rem);
      margin: 0 auto;
      padding: clamp(1rem, 3vw, 3rem);
    }

    .prototype-surface {
      border: 1px solid var(--border);
      border-radius: var(--radius);
      background: var(--surface);
      box-shadow: 0 0.25rem 1.25rem rgb(31 35 40 / 8%);
    }

    .prototype-stack {
      display: grid;
      gap: var(--space);
    }

    .prototype-status[data-state="empty"],
    .prototype-status[data-state="loading"],
    .prototype-status[data-state="error"],
    .prototype-status[data-state="success"] {
      border-radius: var(--radius);
      padding: 0.75rem var(--space);
    }

    .prototype-status[data-state="empty"],
    .prototype-status[data-state="loading"] {
      color: var(--muted);
      background: #f6f8fa;
    }

    .prototype-status[data-state="error"] {
      color: var(--danger);
      background: #ffebe9;
    }

    .prototype-status[data-state="success"] {
      color: var(--success);
      background: #dafbe1;
    }

    [hidden] {
      display: none !important;
    }

    @media (max-width: 48rem) {
      .prototype-frame {
        padding: var(--space);
      }
    }
  </style>
</head>
<body>
  <!--
    Give each page, region, component and meaningful state a stable, unique
    lowercase data-spec-ref such as fr-001:project-list or us2:task-form:validation-error.
    Keep these identifiers invisible. Map each anchor to its behavior and
    original-case requirement_refs in prototype.anchors. For UI comparison,
    check that UAT prototype_refs cover every declared anchor and that each
    scenario shares a requirement ID with each anchor it references.
  -->
  <div
    class="prototype-shell"
    data-spec-ref="us1:root"
    data-prototype-version="1"
  >
    <main class="prototype-frame prototype-stack">
      <section
        class="prototype-surface prototype-stack"
        data-spec-ref="us1:primary-flow"
        data-prototype-state="default"
        style="padding: var(--space)"
      >
        <h1 data-spec-ref="us1:page-title">[PAGE TITLE]</h1>

        <!--
          Represent each applicable state through authentic product interactions.
          Preserve relevant input, navigation and selection across transitions.
          Ensure that failure and recovery follow the product's intended behavior.
          Remove controls whose only purpose is to display a predetermined state.
        -->
        <div
          class="prototype-status"
          data-spec-ref="fr-001:primary-state:empty"
          data-state="empty"
          hidden
        >[EMPTY STATE]</div>
        <div
          class="prototype-status"
          data-spec-ref="fr-001:primary-state:loading"
          data-state="loading"
          hidden
        >[LOADING STATE]</div>
        <div
          class="prototype-status"
          data-spec-ref="fr-001:primary-state:error"
          data-state="error"
          hidden
        >[ERROR STATE]</div>
        <div
          class="prototype-status"
          data-spec-ref="fr-001:primary-state:success"
          data-state="success"
          hidden
        >[SUCCESS STATE]</div>
      </section>
    </main>
  </div>

  <!--
    Implement the intended product actions and their observable consequences
    with local data and inline scripts. Keep records consistent across screens.
    Where an action produces a file, generate it locally from the current data.
    Simulate external dependencies in isolation. Do not call network services,
    load frameworks, use production data or cause live side effects.
  -->
</body>
</html>
