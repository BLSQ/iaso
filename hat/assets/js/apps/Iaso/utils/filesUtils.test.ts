import { describe, expect, it } from 'vitest';
import { formatFileSize } from './filesUtils';

describe('formatFileSize', () => {
    it.each([
        [0, '0 B'],
        [512, '512 B'],
        [1024, '1 KB'],
        [412 * 1024 + 300, '412 KB'],
        [1.2 * 1024 * 1024, '1.2 MB'],
        [3 * 1024 * 1024 * 1024, '3 GB'],
    ])('formats %s bytes as %s', (bytes, expected) => {
        expect(formatFileSize(bytes)).toBe(expected);
    });

    it('returns an empty string when the size is unknown', () => {
        expect(formatFileSize(undefined)).toBe('');
        expect(formatFileSize(null)).toBe('');
    });
});
