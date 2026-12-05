#!/bin/sh
set -eu

LOCALE_FILE="${LOCALEGEN_CONFIG:-/etc/locale.gen}"
mkdir -p /usr/lib/locale

if [ ! -f "$LOCALE_FILE" ]; then
    echo "locale-gen: configuration file not found: $LOCALE_FILE" >&2
    exit 1
fi

if ! command -v localedef >/dev/null 2>&1; then
    echo "locale-gen: localedef not found" >&2
    exit 1
fi

while IFS=' ' read -r locale charset extra || [ -n "${locale:-}" ]; do
    # Ignore empty lines and comments.
    case "${locale:-}" in
        ""|\#*)
            continue
            ;;
    esac

    # Validate configuration entries
    if [ -z "${charset:-}" ] || [ -n "${extra:-}" ]; then
        echo "locale-gen: invalid entry: $locale $charset $extra" >&2
        exit 1
    fi

    # Extract locale definition name
    input="${locale%%.*}"

    # Generate locale
    echo "Generating locale: $locale"
    localedef --replace \
        -i "$input" \
        -f "$charset" \
        "$locale"
done < "$LOCALE_FILE"
echo "locale-gen: finished successfully."