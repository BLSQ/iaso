import { isDefaultCategories } from './utils';

describe('isDefaultCategories', () => {
    it('is true for the new admitted and existing followups, in any order', () => {
        expect(isDefaultCategories('new_admissions,existing_followups')).toBe(
            true,
        );
        expect(isDefaultCategories('existing_followups,new_admissions')).toBe(
            true,
        );
    });

    it('is false for any other selection', () => {
        expect(isDefaultCategories(undefined)).toBe(false);
        expect(isDefaultCategories('')).toBe(false);
        expect(isDefaultCategories('new_admissions')).toBe(false);
        expect(isDefaultCategories('existing_followups')).toBe(false);
        expect(
            isDefaultCategories('new_admissions,existing_followups,exited'),
        ).toBe(false);
    });
});
