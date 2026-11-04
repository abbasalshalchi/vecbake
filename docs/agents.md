# VecBake for AI agents

VecBake turns a camera move in a Blender scene into a 2D vector animation. An agent that can
run Python in Blender, such as one using the Blender MCP connector, can bake with it. Nothing
else needs installing: VecBake starts no server of its own and uses no network.

There are two ways in. Pick by how long the bake will take.

## In the running Blender: small scenes

```python
import bpy
bpy.ops.vecbake.export()
```

This bakes with the settings in the scene's VecBake panel and writes the formats switched on
there. **Blender cannot answer anything until it finishes**, the person at the machine
included, and the Blender MCP connector gives up on an answer after 300 s. So use this for
scenes that bake in seconds: a product, a logo, a few hundred faces. `bpy.ops.vecbake.analyze()`
runs the same bake without writing anything, and takes just as long.

The panel's settings live on `bpy.context.scene.vecbake`. Setting them changes what the person
at the machine sees in the panel, so say so, or put them back afterwards.

## In a separate Blender: anything bigger

Save the .blend, then run a second Blender in the background. It does not touch the person's
window and has no time limit.

```
blender -b --factory-startup scene.blend --python bake.py -- C:/work/out hero
```

```python
# bake.py
import importlib, sys
import addon_utils, bpy

out, basename = sys.argv[sys.argv.index("--") + 1:][:2]

# Extensions live under bl_ext.<repository>, which depends on where VecBake was installed
# from: blender_org from extensions.blender.org, user_default from a zip.
name = next(m.__name__ for m in addon_utils.modules() if m.__name__.endswith(".vecbake"))
addon_utils.enable(name, default_set=False, persistent=False)
vecbake = importlib.import_module(name)

ctx = bpy.context
settings = ctx.scene.vecbake.to_bake_settings(ctx)   # the panel's settings, as saved
vecbake.bake_and_write(ctx, out, basename, settings=settings,
                       formats=("lerpa", "preview"))
```

`--factory-startup` keeps other add-ons out of the process; one of them crashing a background
Blender is not rare (see [gotchas.md](gotchas.md#headless-runs-want---factory-startup)). Change
`settings` before the bake to try something else; it is a plain `BakeSettings`
(`addon/vecbake/settings.py`), and changing it leaves the saved file alone.

## Formats

| Format | Writes |
|---|---|
| `lerpa` | `.svg`, one self-contained animated file for the Lerpa player |
| `json` | `.json`, the same animation without the SVG wrapper |
| `lottie` | `.lottie.json` |
| `svg` | `.start.svg` and `.end.svg`, the first and last frames |
| `still` | `.still.svg`, the current frame with no animation |
| `preview` | `.preview.html`, a page to check the bake in |

Each file is named `<basename>.<camera>.<extension>`, so the guide's example writes
`hero.Camera.svg` and `hero.Camera.preview.html` for a scene whose camera is called Camera.

## Then look

Open the `preview` file in a browser, or render it. The bake says how many elements it drew;
whether they look right is a thing only eyes on the output can tell.

## Why there is no non-blocking call

Version 0.3.0 had one, on `window_manager.vecbake`, which ran the bake in slices on a timer so
Blender could answer between them. The extensions.blender.org review on 4 November 2026 did not
allow the timer or the load handler it needed, and preferred the file gone, so 0.4.0 removed it.
