#!/usr/bin/env zsh
# DTF: Delete Temporary Footprints - Universal Dev Package Cleaner
#
# Now supports: node_modules, python site-packages, Ruby gems, Elixir deps/_build, Go pkg/bin, Rust target, Java Maven/Gradle, and more.
#
# Usage: dtf.sh [--tui] [--dry-run] [--path <dir>]
#
# Best Practices:
# - Always prompt before deleting files/directories.
# - Use concurrency for efficiency, but limit parallelism to avoid system overload.
# - Use clear, numbered, and grouped output for user selection.
# - Support both CLI and TUI (fzf) for flexible UX.
# - Handle errors gracefully and log failures.
# - Exclude sensitive or system directories (e.g., ~/Library).
# - Use set -euo pipefail for robust error handling.
# - Use temporary files for intermediate data, and clean up if needed.
# - Optionally, log a shell message after cleaning.
#
# Author: Jeremiah Pegues
# Email: jeremiah@pegues.io
# Version: 2.0.0

set -euo pipefail
trap 'echo "[ERROR] An unexpected error occurred. Exiting." >&2; exit 1' ERR

TUI=0
DRY_RUN=0
SEARCH_PATH="$HOME"

# Parse args
while [[ $# -gt 0 ]]; do
  case $1 in
    --tui) TUI=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    --path) SEARCH_PATH="$2"; shift 2 ;;
    *) shift ;;
  esac
  done

EXCLUDE_DIR="$HOME/Library"

# Find all relevant package/build/cache dirs for web app dev
find_dirs() {
  {
  echo "[DEBUG] Starting find_dirs function..." >&2

  # Node.js
  echo "[DEBUG] Searching for node_modules directories..." >&2
  find "$SEARCH_PATH" -type d -name 'node_modules' -print 2>/dev/null |
    while read -r d; do
      # Traverse up to find top-level environment directory
      current_dir=$(dirname "$d")
      while [[ -d "$(dirname "$current_dir")/node_modules" ]]; do
        current_dir=$(dirname "$current_dir")
      done
      echo "$current_dir"
    done | sort -u |
    while read -r root; do
      envtype="other"
      if [[ "$root" == *nvm* ]]; then envtype="nvm"; elif [[ "$root" == *asdf* ]]; then envtype="asdf"; elif [[ "$root" == *pyenv* ]]; then envtype="pyenv"; fi
      version=$(echo "$root" | grep -oE 'node/v[0-9.]+|nodejs/[0-9.]+' | head -1 | sed 's|node/v||;s|nodejs/||')
      [[ -z "$version" ]] && version="-"
      size=$(du -sh "$root" 2>/dev/null | awk '{print $1}')
      echo -e "node\t$envtype\t$version\t$root\t$size"
    done
  echo "[DEBUG] Found node_modules root directories." >&2

  # Python
  echo "[DEBUG] Searching for site-packages directories..." >&2
  find "$SEARCH_PATH" -path "$EXCLUDE_DIR/*" -prune -o -type d -name 'site-packages' -print 2>/dev/null |
    grep -v "$EXCLUDE_DIR" |
    while read -r d; do
      # Traverse up to find top-level environment directory
      current_dir=$(dirname "$d")
      while [[ -d "$(dirname "$current_dir")/site-packages" ]]; do
        current_dir=$(dirname "$current_dir")
      done
      echo "$current_dir"
    done | sort -u |
    while read -r root; do
      envtype="other"
      if [[ "$root" == *venv* ]]; then envtype="venv"; elif [[ "$root" == *pyenv* ]]; then envtype="pyenv"; elif [[ "$root" == *asdf* ]]; then envtype="asdf"; elif [[ "$root" == *uv* ]]; then envtype="uv"; fi
      version=$(echo "$root" | grep -oE 'python[0-9.]+|[0-9.]+/site-packages' | head -1 | sed 's|/site-packages||;s|python||')
      [[ -z "$version" ]] && version="-"
      size=$(du -sh "$root" 2>/dev/null | awk '{print $1}')
      echo -e "python\t$envtype\t$version\t$root\t$size"
    done
  echo "[DEBUG] Found site-packages root directories." >&2

  # Ruby
  echo "[DEBUG] Searching for gems directories..." >&2
  find "$SEARCH_PATH" -path "$EXCLUDE_DIR/*" -prune -o -type d -name 'gems' -print 2>/dev/null |
    grep -v "$EXCLUDE_DIR" |
    while read -r d; do
      # Traverse up to find top-level environment directory
      current_dir=$(dirname "$d")
      while [[ -d "$(dirname "$current_dir")/gems" ]]; do
        current_dir=$(dirname "$current_dir")
      done
      echo "$current_dir"
    done | sort -u |
    while read -r root; do
      envtype="other"
      if [[ "$root" == *rbenv* ]]; then envtype="rbenv"; elif [[ "$root" == *rvm* ]]; then envtype="rvm"; elif [[ "$root" == *asdf* ]]; then envtype="asdf"; fi
      version=$(echo "$root" | grep -oE 'ruby-[0-9.]+' | head -1 | sed 's|ruby-||')
      [[ -z "$version" ]] && version="-"
      size=$(du -sh "$root" 2>/dev/null | awk '{print $1}')
      echo -e "ruby\t$envtype\t$version\t$root\t$size"
    done
  echo "[DEBUG] Found gems root directories." >&2

  # Elixir/Phoenix
  echo "[DEBUG] Searching for _build and deps directories..." >&2
  find "$SEARCH_PATH" -path "$EXCLUDE_DIR/*" -prune -o \( -type d \( -name '_build' -o -name 'deps' \) \) -print 2>/dev/null |
    grep -v "$EXCLUDE_DIR" |
    while read -r d; do
      # Traverse up to find top-level environment directory
      current_dir=$(dirname "$d")
      while [[ -d "$(dirname "$current_dir")/_build" || -d "$(dirname "$current_dir")/deps" ]]; do
        current_dir=$(dirname "$current_dir")
      done
      echo "$current_dir"
    done | sort -u |
    while read -r root; do
      envtype="mix"
      version="-"
      size=$(du -sh "$root" 2>/dev/null | awk '{print $1}')
      echo -e "elixir\t$envtype\t$version\t$root\t$size"
    done
  echo "[DEBUG] Found elixir root directories." >&2

  # Go
  echo "[DEBUG] Searching for Go pkg, bin, src directories..." >&2
  find "$SEARCH_PATH" -path "$EXCLUDE_DIR/*" -prune -o -type d \( -name 'pkg' -o -name 'bin' -o -name 'src' \) -print 2>/dev/null |
    grep -E "^$HOME/go/|^$HOME/.cache/go-build" |
    while read -r d; do
      # Traverse up to find top-level environment directory
      current_dir=$(dirname "$d")
      while [[ -d "$(dirname "$current_dir")/pkg" || -d "$(dirname "$current_dir")/bin" || -d "$(dirname "$current_dir")/src" ]]; do
        current_dir=$(dirname "$current_dir")
      done
      echo "$current_dir"
    done | sort -u |
    while read -r root; do
      envtype="go"
      version="-"
      size=$(du -sh "$root" 2>/dev/null | awk '{print $1}')
      echo -e "go\t$envtype\t$version\t$root\t$size"
    done
  echo "[DEBUG] Found Go root directories." >&2

  # Rust
  echo "[DEBUG] Searching for Rust target directories..." >&2
  find "$SEARCH_PATH" -path "$EXCLUDE_DIR/*" -prune -o -type d -name 'target' -print 2>/dev/null |
    grep -v "$EXCLUDE_DIR" |
    while read -r d; do
      # Traverse up to find top-level environment directory
      current_dir=$(dirname "$d")
      while [[ -d "$(dirname "$current_dir")/target" ]]; do
        current_dir=$(dirname "$current_dir")
      done
      echo "$current_dir"
    done | sort -u |
    while read -r root; do
      envtype="cargo"
      version="-"
      size=$(du -sh "$root" 2>/dev/null | awk '{print $1}')
      echo -e "rust\t$envtype\t$version\t$root\t$size"
    done
  echo "[DEBUG] Found Rust root directories." >&2

  # Java
  echo "[DEBUG] Searching for Java .m2 and .gradle directories..." >&2
  find "$SEARCH_PATH" -path "$EXCLUDE_DIR/*" -prune -o -type d \( -name '.m2' -o -name '.gradle' \) -print 2>/dev/null |
    grep -v "$EXCLUDE_DIR" |
    while read -r d; do
      # Traverse up to find top-level environment directory
      current_dir=$(dirname "$d")
      while [[ -d "$(dirname "$current_dir")/.m2" || -d "$(dirname "$current_dir")/.gradle" ]]; do
        current_dir=$(dirname "$current_dir")
      done
      echo "$current_dir"
    done | sort -u |
    while read -r root; do
      envtype="maven"
      if [[ "$root" != *".m2"* ]]; then
        envtype="gradle"
      fi
      version="-"
      size=$(du -sh "$root" 2>/dev/null | awk '{print $1}')
      echo -e "java\t$envtype\t$version\t$root\t$size"
    done
  echo "[DEBUG] Found Java root directories." >&2

  } || {
  echo "[ERROR] An error occurred during find_dirs execution." >&2
  exit 1
  }
}

# Build TSV and number rows
list_file="/tmp/modules_and_pycache.tsv"
echo -e "type\tenvtype\tversion\tpath\tsize" > "$list_file"
find_dirs >> "$list_file"
awk 'NR>1{print NR-1"\t"$0}' "$list_file" > "$list_file.num"
cat "$list_file.num"

echo "Delete? all/abort/[number,comma,range]: "
if [[ $TUI -eq 1 && -x "$(command -v fzf)" ]]; then
  # TUI selection with fzf
  sel=$(cat "$list_file.num" | fzf --multi --prompt="Select directories to delete: " | awk '{print $1}' | paste -sd, -)
else
  read -r sel
fi

if [[ "$sel" == "abort" ]]; then
  echo "Aborted."; exit 0
fi

if [[ "$sel" == "all" ]]; then
  to_delete=$(awk '{print $5}' "$list_file.num")
else
  # Parse numbers, ranges, commas
  to_delete=$(awk -v sel="$sel" 'BEGIN{split(sel,a,",");for(i in a){if(a[i]~/-/){split(a[i],r,"-");for(j=r[1];j<=r[2];j++)b[j]=1}else b[a[i]]=1}} NR>0&&b[$1]{print $5}' "$list_file.num")
fi

if [[ -z "$to_delete" ]]; then
  echo "[ERROR] No valid selection made. Exiting." >&2
  exit 1
fi

# Add dry-run support and shell message logging
if [[ $DRY_RUN -eq 1 ]]; then
  echo "[DRY RUN] Would delete:"
  cat "$list_file.num" | awk '{print $5}'
  exit 0
fi

echo "Calculating disk usage..."
du -shc $to_delete 2>/dev/null | tee /tmp/delete_space.log || echo "[WARN] Disk usage calculation failed."
total=$(tail -1 /tmp/delete_space.log | awk '{print $1}')
echo "Total disk space to be freed: $total"
read -r -p "Proceed with deletion? (Y/n): " yn
if [[ $yn =~ ^[Yy]$ || -z $yn ]]; then
  echo "Starting concurrent deletion (max 8 at a time)..."
  i=0
  for d in $to_delete; do
    ((i=i%8)); ((i++==0)) && wait
    (
      echo "Deleting: $d"
      if rm -rf "$d"; then
        echo "Deleted: $d"
      else
        echo "[ERROR] Failed: $d" >&2
      fi
    ) &
  done
  wait
  echo "All deletions complete."
else
  echo "Aborted."
fi

# After deletion, optionally add a shell message to the relevant environment files
if [[ $DRY_RUN -eq 0 ]]; then
  for d in $to_delete; do
    # Node.js: nvm/asdf/pyenv
    if [[ "$d" == *nvm* ]]; then
      rc="$HOME/.nvmrc"
      msg="# DTF: node_modules for nvm environment cleared on $(date +%Y-%m-%d) using DTF. Run 'npm install' as needed."
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    elif [[ "$d" == *asdf* ]]; then
      rc="$HOME/.tool-versions"
      msg="# DTF: asdf-managed packages cleared on $(date +%Y-%m-%d) using DTF. Reinstall as needed."
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    elif [[ "$d" == *pyenv* ]]; then
      rc="$HOME/.python-version"
      msg="# DTF: pyenv-managed site-packages cleared on $(date +%Y-%m-%d) using DTF. Reinstall as needed."
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    elif [[ "$d" == *venv* ]]; then
      rc="$d/../../bin/activate"
      msg="# DTF: venv site-packages cleared on $(date +%Y-%m-%d) using DTF. Run 'pip install -r requirements.txt' as needed."
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    elif [[ "$d" == *rbenv* ]]; then
      rc="$HOME/.rbenv/version"
      msg="# DTF: rbenv gems cleared on $(date +%Y-%m-%d) using DTF. Run 'bundle install' as needed."
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    elif [[ "$d" == *rvm* ]]; then
      rc="$HOME/.rvmrc"
      msg="# DTF: rvm gems cleared on $(date +%Y-%m-%d) using DTF. Run 'bundle install' as needed."
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    elif [[ "$d" == *mix* || "$d" == *_build* || "$d" == *deps* ]]; then
      rc="$d/../../.iex.exs"
      msg="# DTF: Elixir/Phoenix build/deps cleared on $(date +%Y-%m-%d) using DTF. Run 'mix deps.get' as needed."
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    elif [[ "$d" == *go* ]]; then
      rc="$HOME/go/env"
      msg="# DTF: Go build/cache cleared on $(date +%Y-%m-%d) using DTF. Run 'go mod download' as needed."
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    elif [[ "$d" == *cargo* || "$d" == *target* ]]; then
      rc="$HOME/.cargo/env"
      msg="# DTF: Rust target/cache cleared on $(date +%Y-%m-%d) using DTF. Run 'cargo build' as needed."
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    elif [[ "$d" == *.m2* ]]; then
      rc="$HOME/.m2/settings.xml"
      msg="<!-- DTF: Maven repo cleared on $(date +%Y-%m-%d) using DTF. Run 'mvn install' as needed. -->"
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    elif [[ "$d" == *.gradle* ]]; then
      rc="$HOME/.gradle/gradle.properties"
      msg="# DTF: Gradle cache cleared on $(date +%Y-%m-%d) using DTF. Run 'gradle build' as needed."
      [[ -f $rc ]] && (grep -q "$msg" "$rc" || echo "$msg" >> "$rc")
    fi
  done
fi
