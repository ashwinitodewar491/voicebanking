package com.voicebanking.utils;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.Map;

/**
 * Addresses and phone numbers that are kept out of the repo. An environment variable (such as one set by
 * Jenkins or a vault) wins over the {@code .env} file in the project root, or the file named in
 * {@code VB_ENV_FILE}. The names are listed in README.md.
 */
public final class EnvConfig {

    private static final Map<String, String> FILE_VALUES = readEnvFile();

    private EnvConfig() {
    }

    /** The value of {@code name}; fails with a clear message if it is not set anywhere. */
    public static String get(String name) {
        String value = System.getenv(name);
        if (value == null || value.isBlank()) {
            value = FILE_VALUES.get(name);
        }
        if (value == null || value.isBlank()) {
            throw new IllegalStateException(name + " is not set. Add it to .env in the project root (see README.md), or set "
                    + name + " as an environment variable.");
        }
        return value.trim();
    }

    private static Map<String, String> readEnvFile() {
        Map<String, String> values = new HashMap<>();
        String named = System.getenv("VB_ENV_FILE");
        Path file = Path.of(named == null || named.isBlank() ? ".env" : named.trim());
        if (!Files.isRegularFile(file)) {
            return values;
        }
        try {
            for (String line : Files.readString(file).replace("\uFEFF", "").split("\\R")) {
                int equals = line.indexOf('=');
                if (equals > 0 && !line.stripLeading().startsWith("#")) {
                    values.put(line.substring(0, equals).trim(),
                            line.substring(equals + 1).trim().replaceAll("^[\"']+|[\"']+$", ""));
                }
            }
        } catch (IOException e) {
            throw new UncheckedIOException("Could not read " + file, e);
        }
        return values;
    }
}
