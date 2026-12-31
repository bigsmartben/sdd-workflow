# Confirmed retirement diff

Apply these change shapes only to the confirmed paths of the approved plan.
Repeat the deletion for each retired file. Include the reference edit only
for a surviving reference explicitly in scope.

```diff
--- a/[confirmed retired path]
+++ /dev/null
@@ -1 +0,0 @@
-[complete retired content]

--- a/[authorized surviving file]
+++ b/[authorized surviving file]
@@ -1 +1 @@
-[reference to the retired asset]
+[approved surviving reference]
```

Return the observed `deleted_paths` and the residual reference and
regression check results.
