#!/bin/bash
# =============================================================================
# dtf.d - Developer & Temp File Disk Flush
# =============================================================================
#
# Comprehensive cache and temporary file cleanup for macOS developer environments.
# Clears developer tool caches, application caches, Docker artifacts, and
# system-level temporary files to reclaim disk space.
#
# Architecture:
#   - Phased cleanup: developer caches -> app caches -> Docker -> system temps
#   - Dry-run mode by default (--force to execute)
#   - Structured logging to ~/Library/Logs/dtf.d/dtf.log
#   - JSON summary output for integration with CCEM APM
#   - Handles root-owned files gracefully (warns, offers sudo escalation)
#
# Usage:
#   dtf.d                    # Dry run - show what would be cleared
#   dtf.d --force            # Execute cleanup
#   dtf.d --force --docker   # Include Docker system prune
#   dtf.d --force --sudo     # Escalate to sudo for root-owned caches
#   dtf.d --status           # Show current cache sizes only
#   dtf.d --help             # Show usage
#
# Categories:
#   [DEV]    Developer tool caches (npm, pip, uv, cargo, homebrew, etc.)
#   [APP]    Application caches (browsers, Spotify, VS Code, etc.)
#   [BUILD]  Build artifacts (puppeteer, playwright, electron, typescript)
#   [DOCKER] Docker images, containers, volumes, build cache
#   [SYS]    System logs and temporary files
#
# Exit Codes:
#   0 - Success (or dry run completed)
#   1 - Invalid arguments
#   2 - Partial failure (some caches could not be cleared)
#
# Dependencies: bash 4+, du, df, rm, jq (optional, for JSON output)
#
# Author: Jeremiah (via Claude Code)
# Created: 2026-02-12
# =============================================================================

set -uo pipefail

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
readonly SCRIPT_NAME="dtf.d"
readonly SCRIPT_VERSION="1.0.0"
readonly LOG_DIR="$HOME/Library/Logs/dtf.d"
readonly LOG_FILE="$LOG_DIR/dtf.log"
readonly MAX_LOG_SIZE_MB=10
readonly MAX_LOG_FILES=5

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
FORCE=false
INCLUDE_DOCKER=false
USE_SUDO=false
STATUS_ONLY=false
TOTAL_FREED=0
ERRORS=0
SKIPPED=0

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
mkdir -p "$LOG_DIR"

log() {
    local level="$1"
    shift
    local msg="$*"
    local timestamp
    timestamp="$(date '+%Y-%m-%d %H:%M:%S')"
    echo "${timestamp} [${SCRIPT_NAME}] [${level}] ${msg}" >> "$LOG_FILE"

    # Console output with level-based formatting
    case "$level" in
        INFO)    echo "  ${msg}" ;;
        OK)      echo "  [OK] ${msg}" ;;
        WARN)    echo "  [WARN] ${msg}" ;;
        ERROR)   echo "  [ERROR] ${msg}" ;;
        SKIP)    echo "  [SKIP] ${msg}" ;;
        HEADER)  echo "" ; echo "=== ${msg} ===" ;;
        SUMMARY) echo "  ${msg}" ;;
        *)       echo "  ${msg}" ;;
    esac
}

# Rotate logs if they exceed MAX_LOG_SIZE_MB
rotate_logs() {
    if [ -f "$LOG_FILE" ]; then
        local size_mb
        size_mb=$(du -m "$LOG_FILE" 2>/dev/null | cut -f1)
        if [ "${size_mb:-0}" -ge "$MAX_LOG_SIZE_MB" ]; then
            for i in $(seq $((MAX_LOG_FILES - 1)) -1 1); do
                [ -f "${LOG_FILE}.${i}" ] && mv "${LOG_FILE}.${i}" "${LOG_FILE}.$((i + 1))"
            done
            mv "$LOG_FILE" "${LOG_FILE}.1"
            log INFO "Log rotated (exceeded ${MAX_LOG_SIZE_MB}MB)"
        fi
    fi
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Get directory size in bytes (returns 0 if path doesn't exist)
get_size_bytes() {
    local path="$1"
    if [ -e "$path" ]; then
        du -sk "$path" 2>/dev/null | awk '{print $1 * 1024}' || echo 0
    else
        echo 0
    fi
}

# Format bytes to human-readable
format_bytes() {
    local bytes="$1"
    if [ "$bytes" -ge 1073741824 ]; then
        echo "$(echo "scale=1; $bytes / 1073741824" | bc)G"
    elif [ "$bytes" -ge 1048576 ]; then
        echo "$(echo "scale=1; $bytes / 1048576" | bc)M"
    elif [ "$bytes" -ge 1024 ]; then
        echo "$(echo "scale=0; $bytes / 1024" | bc)K"
    else
        echo "${bytes}B"
    fi
}

# Get available disk space in bytes
get_free_space() {
    df -k / | tail -1 | awk '{print $4 * 1024}'
}

# Clear a cache path with logging
# Usage: clear_cache "CATEGORY" "description" "/path/to/cache" [glob_pattern]
clear_cache() {
    local category="$1"
    local description="$2"
    local path="$3"
    local pattern="${4:-}"

    local target="$path"
    [ -n "$pattern" ] && target="${path}/${pattern}"

    if [ ! -e "$path" ]; then
        log SKIP "[${category}] ${description} - not found: ${path}"
        return 0
    fi

    local size_before
    size_before=$(get_size_bytes "$path")

    if [ "$size_before" -eq 0 ]; then
        log SKIP "[${category}] ${description} - empty"
        return 0
    fi

    local human_size
    human_size=$(format_bytes "$size_before")

    if [ "$FORCE" = false ]; then
        log INFO "[${category}] ${description}: ${human_size} -- ${path}"
        TOTAL_FREED=$((TOTAL_FREED + size_before))
        return 0
    fi

    # Attempt removal
    log INFO "[${category}] Clearing ${description} (${human_size})..."

    if [ -n "$pattern" ]; then
        # shellcheck disable=SC2086
        rm -rf ${target} 2>/dev/null
    else
        rm -rf "$target" 2>/dev/null
    fi

    local exit_code=$?

    if [ $exit_code -ne 0 ]; then
        # Check if root-owned files are the issue
        if [ "$USE_SUDO" = true ]; then
            log WARN "[${category}] Retrying with sudo: ${description}"
            if [ -n "$pattern" ]; then
                # shellcheck disable=SC2086
                sudo rm -rf ${target} 2>/dev/null
            else
                sudo rm -rf "$target" 2>/dev/null
            fi
        fi
    fi

    # Quarantine flag removal for stubborn macOS caches
    if [ -e "$path" ]; then
        xattr -r -d com.apple.quarantine "$path" 2>/dev/null || true
        rm -rf "$path" 2>/dev/null || true
    fi

    # Verify cleanup
    local size_after
    size_after=$(get_size_bytes "$path")
    local freed=$((size_before - size_after))

    if [ "$freed" -gt 0 ]; then
        TOTAL_FREED=$((TOTAL_FREED + freed))
        log OK "[${category}] ${description}: freed $(format_bytes $freed)"
    elif [ -e "$path" ]; then
        log WARN "[${category}] ${description}: could not fully clear (root-owned files, use --sudo)"
        ERRORS=$((ERRORS + 1))
    else
        TOTAL_FREED=$((TOTAL_FREED + size_before))
        log OK "[${category}] ${description}: freed ${human_size}"
    fi
}

# Clear via a CLI command instead of rm
clear_via_command() {
    local category="$1"
    local description="$2"
    local check_cmd="$3"
    local clear_cmd="$4"

    if ! eval "$check_cmd" >/dev/null 2>&1; then
        log SKIP "[${category}] ${description} - command not available"
        return 0
    fi

    if [ "$FORCE" = false ]; then
        log INFO "[${category}] ${description} -- via: ${clear_cmd}"
        return 0
    fi

    log INFO "[${category}] Clearing ${description}..."
    local output
    if output=$(eval "$clear_cmd" 2>&1); then
        log OK "[${category}] ${description}: cleared"
    else
        log WARN "[${category}] ${description}: ${output}"
        ERRORS=$((ERRORS + 1))
    fi
}

# ---------------------------------------------------------------------------
# Cleanup Phases
# ---------------------------------------------------------------------------

phase_developer_caches() {
    log HEADER "Developer Tool Caches [DEV]"

    # npm
    clear_cache "DEV" "npm cache" "$HOME/.npm"

    # pip
    clear_via_command "DEV" "pip cache" \
        "command -v pip3" \
        "pip3 cache purge 2>/dev/null || pip cache purge 2>/dev/null"

    # uv (Python package manager)
    clear_cache "DEV" "uv cache" "$HOME/.cache/uv"

    # Cargo registry (Rust)
    clear_cache "DEV" "Cargo registry" "$HOME/.cargo/registry"

    # Homebrew
    clear_cache "DEV" "Homebrew downloads" "$HOME/Library/Caches/Homebrew"
    clear_via_command "DEV" "Homebrew cleanup" \
        "command -v brew" \
        "brew cleanup --prune=all -s 2>/dev/null"

    # Go module cache
    clear_via_command "DEV" "Go module cache" \
        "command -v go" \
        "go clean -modcache 2>/dev/null"

    # Gradle
    clear_cache "DEV" "Gradle cache" "$HOME/.gradle/caches"

    # Maven
    clear_cache "DEV" "Maven repository" "$HOME/.m2/repository"

    # CocoaPods
    clear_cache "DEV" "CocoaPods cache" "$HOME/Library/Caches/CocoaPods"

    # Yarn
    clear_cache "DEV" "Yarn cache" "$HOME/Library/Caches/Yarn"

    # pnpm
    clear_cache "DEV" "pnpm store" "$HOME/Library/pnpm/store"
}

phase_build_caches() {
    log HEADER "Build & Tool Caches [BUILD]"

    # Puppeteer (browser binaries)
    clear_cache "BUILD" "Puppeteer browsers" "$HOME/.cache/puppeteer"

    # Playwright (browser binaries)
    clear_cache "BUILD" "Playwright browsers" "$HOME/Library/Caches/ms-playwright"
    clear_cache "BUILD" "Playwright Go browsers" "$HOME/Library/Caches/ms-playwright-go"

    # Chrome DevTools MCP
    clear_cache "BUILD" "Chrome DevTools MCP" "$HOME/.cache/chrome-devtools-mcp"

    # Electron
    clear_cache "BUILD" "Electron cache" "$HOME/Library/Caches/electron"

    # TypeScript
    clear_cache "BUILD" "TypeScript cache" "$HOME/Library/Caches/typescript"

    # Node cache
    clear_cache "BUILD" "Node cache" "$HOME/.cache/node"

    # Prisma engines
    clear_cache "BUILD" "Prisma engines" "$HOME/.cache/prisma"

    # Turbo
    clear_cache "BUILD" "Turbo cache" "$HOME/Library/Caches/turbo"

    # Next.js
    clear_cache "BUILD" "Next.js cache" "$HOME/.next/cache"
}

phase_app_caches() {
    log HEADER "Application Caches [APP]"

    # Browsers
    clear_cache "APP" "Google Chrome cache" "$HOME/Library/Caches/Google"
    clear_cache "APP" "Microsoft Edge cache" "$HOME/Library/Caches/Microsoft Edge"
    clear_cache "APP" "Brave cache" "$HOME/Library/Caches/BraveSoftware"

    # Media / Productivity
    clear_cache "APP" "Spotify cache" "$HOME/Library/Caches/com.spotify.client"
    clear_cache "APP" "Splice cache" "$HOME/Library/Caches/com.splice.Splice"

    # AI / Dev tools
    clear_cache "APP" "OpenAI (Atlas) cache" "$HOME/Library/Caches/com.openai.atlas"
    clear_cache "APP" "ChatGPT cache" "$HOME/Library/Caches/com.openai.chat"
    clear_cache "APP" "Ollama cache" "$HOME/Library/Caches/ollama"

    # IDEs
    clear_cache "APP" "VS Code ShipIt cache" "$HOME/Library/Caches/com.microsoft.VSCode.ShipIt"

    # Project management
    clear_cache "APP" "Notion ShipIt cache" "$HOME/Library/Caches/notion.id.ShipIt"
    clear_cache "APP" "Linear updater cache" "$HOME/Library/Caches/@lineardesktop-updater"

    # System / Other
    clear_cache "APP" "Adobe caches" "$HOME/Library/Caches/Adobe"
    clear_cache "APP" "SiriTTS cache" "$HOME/Library/Caches/SiriTTS"
    clear_cache "APP" "Limitless cache" "$HOME/Library/Caches/ai.limitless.desktop"
    clear_cache "APP" "iMazing cache" "$HOME/Library/Caches/iMazing"
}

phase_docker() {
    log HEADER "Docker Cleanup [DOCKER]"

    if [ "$INCLUDE_DOCKER" = false ]; then
        log SKIP "[DOCKER] Skipped (use --docker to include)"
        return 0
    fi

    if ! docker info >/dev/null 2>&1; then
        log WARN "[DOCKER] Docker daemon not running"
        log INFO "[DOCKER] Start Docker first: open -a Docker"
        SKIPPED=$((SKIPPED + 1))
        return 0
    fi

    if [ "$FORCE" = false ]; then
        log INFO "[DOCKER] Docker system disk usage:"
        docker system df 2>/dev/null | while IFS= read -r line; do
            log INFO "  $line"
        done
        return 0
    fi

    log INFO "[DOCKER] Running docker system prune -af --volumes..."
    local output
    if output=$(docker system prune -af --volumes 2>&1); then
        # Extract reclaimed space from docker output
        local reclaimed
        reclaimed=$(echo "$output" | grep -oE 'Total reclaimed space: .+' || echo "unknown")
        log OK "[DOCKER] Pruned: ${reclaimed}"
    else
        log ERROR "[DOCKER] Prune failed: ${output}"
        ERRORS=$((ERRORS + 1))
    fi
}

phase_system_temps() {
    log HEADER "System Logs & Temps [SYS]"

    # Large log directories
    clear_cache "SYS" "Adobe logs" "$HOME/Library/Logs/Adobe"
    clear_cache "SYS" "Citrix logs" "$HOME/Library/Logs/Citrix Workspace"
    clear_cache "SYS" "CreativeCloud logs" "$HOME/Library/Logs/CreativeCloud"
    clear_cache "SYS" "Claude logs" "$HOME/Library/Logs/Claude"
    clear_cache "SYS" "Limitless logs" "$HOME/Library/Logs/ai.limitless.desktop"

    # macOS derived data (Xcode)
    clear_cache "SYS" "Xcode DerivedData" "$HOME/Library/Developer/Xcode/DerivedData"

    # macOS shared cache (safe; system rebuilds automatically)
    clear_cache "SYS" "Saved Application State" "$HOME/Library/Saved Application State"
}

# ---------------------------------------------------------------------------
# Summary & Reporting
# ---------------------------------------------------------------------------

print_summary() {
    local free_after
    free_after=$(get_free_space)

    echo ""
    echo "==========================================="
    if [ "$FORCE" = true ]; then
        echo " CLEANUP COMPLETE"
    else
        echo " DRY RUN COMPLETE (use --force to execute)"
    fi
    echo "==========================================="

    local label="Estimated reclaimable"
    [ "$FORCE" = true ] && label="Total freed"

    log SUMMARY "${label}: $(format_bytes $TOTAL_FREED)"
    log SUMMARY "Disk available now: $(format_bytes $free_after)"

    if [ "$ERRORS" -gt 0 ]; then
        log SUMMARY "Warnings/Errors: ${ERRORS} (check ${LOG_FILE})"
    fi
    if [ "$SKIPPED" -gt 0 ]; then
        log SUMMARY "Skipped: ${SKIPPED} categories"
    fi

    echo "==========================================="
    echo ""

    # Log structured summary for APM integration
    {
        echo "$(date '+%Y-%m-%d %H:%M:%S') [${SCRIPT_NAME}] [SUMMARY] {"
        echo "  \"mode\": \"$([ "$FORCE" = true ] && echo 'execute' || echo 'dry_run')\","
        echo "  \"total_freed_bytes\": ${TOTAL_FREED},"
        echo "  \"total_freed_human\": \"$(format_bytes $TOTAL_FREED)\","
        echo "  \"disk_available_bytes\": ${free_after},"
        echo "  \"disk_available_human\": \"$(format_bytes $free_after)\","
        echo "  \"errors\": ${ERRORS},"
        echo "  \"skipped\": ${SKIPPED},"
        echo "  \"docker_included\": ${INCLUDE_DOCKER},"
        echo "  \"sudo_used\": ${USE_SUDO}"
        echo "}"
    } >> "$LOG_FILE"
}

show_status() {
    echo ""
    echo "=== dtf.d Cache Status ==="
    echo ""

    local grand_total=0

    local caches=(
        "DEV:npm cache:$HOME/.npm"
        "DEV:uv cache:$HOME/.cache/uv"
        "DEV:Cargo registry:$HOME/.cargo/registry"
        "DEV:Homebrew:$HOME/Library/Caches/Homebrew"
        "BUILD:Puppeteer:$HOME/.cache/puppeteer"
        "BUILD:Playwright:$HOME/Library/Caches/ms-playwright"
        "BUILD:Chrome DevTools MCP:$HOME/.cache/chrome-devtools-mcp"
        "BUILD:Electron:$HOME/Library/Caches/electron"
        "BUILD:TypeScript:$HOME/Library/Caches/typescript"
        "APP:Chrome:$HOME/Library/Caches/Google"
        "APP:Edge:$HOME/Library/Caches/Microsoft Edge"
        "APP:Brave:$HOME/Library/Caches/BraveSoftware"
        "APP:Spotify:$HOME/Library/Caches/com.spotify.client"
        "APP:OpenAI:$HOME/Library/Caches/com.openai.atlas"
        "APP:ChatGPT:$HOME/Library/Caches/com.openai.chat"
        "APP:VS Code:$HOME/Library/Caches/com.microsoft.VSCode.ShipIt"
        "SYS:Adobe logs:$HOME/Library/Logs/Adobe"
        "SYS:Xcode DerivedData:$HOME/Library/Developer/Xcode/DerivedData"
    )

    printf "  %-8s %-25s %10s\n" "CAT" "CACHE" "SIZE"
    printf "  %-8s %-25s %10s\n" "--------" "-------------------------" "----------"

    for entry in "${caches[@]}"; do
        IFS=':' read -r cat name path <<< "$entry"
        local size
        size=$(get_size_bytes "$path")
        if [ "$size" -gt 0 ]; then
            printf "  %-8s %-25s %10s\n" "[$cat]" "$name" "$(format_bytes $size)"
            grand_total=$((grand_total + size))
        fi
    done

    echo ""
    printf "  %-8s %-25s %10s\n" "" "TOTAL RECLAIMABLE" "$(format_bytes $grand_total)"

    # Docker (separate check)
    if docker info >/dev/null 2>&1; then
        echo ""
        echo "  Docker:"
        docker system df 2>/dev/null | while IFS= read -r line; do
            echo "    $line"
        done
    fi

    echo ""
    echo "  Disk: $(df -h / | tail -1 | awk '{print $4 " available of " $2 " (" $5 " used)"}')"
    echo ""
}

# ---------------------------------------------------------------------------
# Usage
# ---------------------------------------------------------------------------

show_help() {
    cat << 'HELP'
dtf.d - Developer & Temp File Disk Flush

USAGE:
    dtf.d [OPTIONS]

OPTIONS:
    (none)          Dry run - show what would be cleared with sizes
    --force         Execute cleanup (actually delete files)
    --docker        Include Docker system prune (requires --force)
    --sudo          Escalate to sudo for root-owned caches (cargo, etc.)
    --status        Show current cache sizes without clearing
    --help          Show this help message
    --version       Show version

EXAMPLES:
    dtf.d                        # See what can be cleared
    dtf.d --force                # Clear all developer & app caches
    dtf.d --force --docker       # Also prune Docker
    dtf.d --force --sudo         # Also clear root-owned caches
    dtf.d --status               # Just show cache sizes

LOG:
    ~/Library/Logs/dtf.d/dtf.log

HELP
}

# ---------------------------------------------------------------------------
# Argument Parsing
# ---------------------------------------------------------------------------

parse_args() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --force)    FORCE=true ;;
            --docker)   INCLUDE_DOCKER=true ;;
            --sudo)     USE_SUDO=true ;;
            --status)   STATUS_ONLY=true ;;
            --help|-h)  show_help; exit 0 ;;
            --version)  echo "${SCRIPT_NAME} v${SCRIPT_VERSION}"; exit 0 ;;
            *)
                echo "Unknown option: $1"
                echo "Run '${SCRIPT_NAME} --help' for usage"
                exit 1
                ;;
        esac
        shift
    done
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

main() {
    parse_args "$@"
    rotate_logs

    log INFO "--- ${SCRIPT_NAME} v${SCRIPT_VERSION} started ($(date '+%Y-%m-%d %H:%M:%S')) ---"
    log INFO "Mode: $([ "$FORCE" = true ] && echo 'EXECUTE' || echo 'DRY RUN')"

    if [ "$STATUS_ONLY" = true ]; then
        show_status
        exit 0
    fi

    local free_before
    free_before=$(get_free_space)
    log INFO "Disk available before: $(format_bytes $free_before)"

    if [ "$FORCE" = false ]; then
        echo ""
        echo "DRY RUN - showing reclaimable space (use --force to execute)"
    fi

    phase_developer_caches
    phase_build_caches
    phase_app_caches
    phase_docker
    phase_system_temps

    print_summary

    # Exit code based on errors
    if [ "$ERRORS" -gt 0 ]; then
        exit 2
    fi
    exit 0
}

main "$@"
