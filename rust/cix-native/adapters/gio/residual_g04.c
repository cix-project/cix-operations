// SPDX-License-Identifier: MIT
// CIX-39 G04 proposal only; build/run remains separately admitted.
#include "cix-gconverter.h"
#include <string.h>

int main(int argc, char **argv)
{
    if (argc != 3)
        return 2; // retained A(P) path and its full lowercase SHA256
    GError *error = NULL;
    GFile *file = g_file_new_for_path(argv[1]);
    GFileInputStream *stream = g_file_read(file, NULL, &error);
    g_object_unref(file);
    if (stream == NULL) {
        g_clear_error(&error);
        return 1;
    }
    // Bounded fixture read; this does not establish path custody.
    guint8 *archive = g_malloc(65537);
    gsize size = 0;
    gboolean read_ok = g_input_stream_read_all(G_INPUT_STREAM(stream), archive,
                                               65537, &size, NULL, &error);
    gboolean close_ok = g_input_stream_close(G_INPUT_STREAM(stream), NULL, NULL);
    g_object_unref(stream);
    if (!read_ok || !close_ok || size == 0 || size > 65536) {
        g_clear_error(&error);
        g_free(archive);
        return 1;
    }
    gchar *sha = g_compute_checksum_for_data(G_CHECKSUM_SHA256, archive, size);
    gboolean identity_ok = strlen(argv[2]) == 64 && strcmp(sha, argv[2]) == 0;
    g_free(sha);
    if (!identity_ok) {
        g_free(archive);
        return 1;
    }

    cix_options_v1 options;
    if (cix_options_v1_default(&options) != CIX_STATUS_OK) {
        g_free(archive);
        return 1;
    }
    options.memory_limit = 64U << 20;
    options.output_limit = 1U << 20;
    options.workers = 1;
    CixGConverter *codec = cix_gconverter_new(FALSE, &options, &error);
    if (codec == NULL) {
        g_clear_error(&error);
        g_free(archive);
        return 1;
    }
    guint8 byte = 0, plain[6] = {0};
    gsize used = 99, made = 99, offset = 0, count = 0;
    GConverterResult result = g_converter_convert(G_CONVERTER(codec), archive,
        size, &byte, 1, G_CONVERTER_FLUSH, &used, &made, &error);
    gboolean ok = result == G_CONVERTER_ERROR &&
        g_error_matches(error, G_IO_ERROR, G_IO_ERROR_NOT_SUPPORTED) &&
        used == 0 && made == 0;
    g_print("G04 flush result=%d used=%zu made=%zu not_supported=%d\n",
            (int)result, (size_t)used, (size_t)made, (int)ok);
    g_clear_error(&error);

    gboolean finished = FALSE;
    // No reset: successful exact decode demonstrates nonsticky refusal.
    for (guint call = 0; ok && call < 100000; ++call) {
        used = made = 0;
        result = g_converter_convert(G_CONVERTER(codec), archive + offset,
            size - offset, &byte, 1, G_CONVERTER_INPUT_AT_END,
            &used, &made, &error);
        g_print("G04 call=%u result=%d used=%zu made=%zu error=%d\n",
                call, (int)result, (size_t)used, (size_t)made,
                error == NULL ? 0 : error->code);
        if (error != NULL || used > size - offset || made > 1 ||
            count + made > sizeof plain) {
            ok = FALSE;
            break;
        }
        offset += used;
        if (made)
            plain[count++] = byte;
        if (result == G_CONVERTER_FINISHED) {
            finished = TRUE;
            break;
        }
        if (result != G_CONVERTER_CONVERTED || (used == 0 && made == 0))
            ok = FALSE;
    }
    static const guint8 expected[6] = {0, 1, 2, 255, 65, 66};
    ok = ok && finished && offset == size && count == sizeof expected &&
         memcmp(plain, expected, sizeof expected) == 0;
    // No file publication; stack output stays provisional until this check.
    g_print("G04 finished=%d consumed=%zu archive=%zu plaintext=%zu exact=%d\n",
            (int)finished, (size_t)offset, (size_t)size, (size_t)count, (int)ok);
    g_clear_error(&error);
    g_object_unref(codec);
    g_free(archive);
    return ok ? 0 : 1;
}
