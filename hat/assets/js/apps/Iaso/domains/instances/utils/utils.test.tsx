import moment from 'moment';
import { longDateFormats } from 'Iaso/utils/dates';
import { formatValue, getExportUrl } from '.';

const setLocale = (code: string) => {
    moment.locale(code);
    moment.updateLocale(code, {
        longDateFormat: longDateFormats[code],
        week: {
            dow: 1,
        },
    });
};

describe('formatValue', () => {
    beforeAll(() => {
        setLocale('en');
    });
    it('should leave number as is', () => {
        expect(formatValue('4')).to.eql('4');
    });
    it('should convert day in api format to locale format', () => {
        expect(formatValue('2020-02-02')).to.eql('02/02/2020');
    });
    it('should convert date time in api to locale format', () => {
        expect(formatValue('2020-02-02 02:20')).to.eql('02/02/2020 02:20');
    });
    it('should leave string as is', () => {
        expect(formatValue('hello')).to.eql('hello');
    });
});

describe('getExportUrl', () => {
    it('asks for translated column titles when a language is given', () => {
        expect(getExportUrl({ formIds: '1' }, 'csv', 'en')).to.eql(
            '/api/instances/?form_ids=1&csv=true&lang=en',
        );
    });
    it('has no lang param by default: the parquet export rejects it', () => {
        expect(getExportUrl({ formIds: '1' }, 'parquet')).to.eql(
            '/api/instances/?form_ids=1&parquet=true',
        );
    });
});
