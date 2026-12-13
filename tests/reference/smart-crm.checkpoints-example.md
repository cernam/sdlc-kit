# Smart CRM's CLAUDE.md CHECKPOINTS example, as CH0120-TOOL-2612121311 leaves it

    CHECKPOINTS
      tests/RUBRICS.md:41        new E2E test - yes, Picker replaces a select
                                 "any change to a form control's markup"
      tests/RUBRICS.md:18       security surface - no
                                 "no new network call, no RLS-relevant column"
      tests/RUBRICS.md:63  accessibility - yes, new interactive widget
                                 "non-text contrast of UI components: 3:1 min"
                                 screenshot: the ui-states folder
      docs/DESIGN-SYSTEM.md:119  identity values - untouched, radius on scale
                                 "no raw hex, no raw font-size, no raw radius anywhere outside the `:root` block"
