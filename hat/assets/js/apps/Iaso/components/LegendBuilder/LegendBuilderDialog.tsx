import React, { FunctionComponent, useCallback, useMemo } from 'react';

import Add from '@mui/icons-material/Add';
import Button from '@mui/material/Button/Button';
import {
    ConfirmCancelModal,
    IntlMessage,
    makeFullModal,
    useSafeIntl,
} from 'bluesquare-components';
import { useFormik } from 'formik';
import * as Yup from 'yup';
import { EditIconButton } from '../Buttons/EditIconButton';
import { MESSAGES } from './messages';
import { ScaleThreshold } from './types';
import { getRangeValues, getScaleThreshold } from './utils';
import { LegendBuilder } from './index';

type Props = {
    titleMessage: IntlMessage;
    isOpen: boolean;
    closeDialog: () => void;
    onConfirm: (threshold?: ScaleThreshold) => void;
    threshold?: ScaleThreshold;
};

const validationSchema = Yup.object().shape({
    rangeValues: Yup.array().of(
        Yup.object().shape({
            percent: Yup.number(),
            color: Yup.string(),
            id: Yup.string(),
        }),
    ),
});

const LegendBuilderDialog: FunctionComponent<Props> = ({
    titleMessage,
    isOpen,
    closeDialog,
    onConfirm,
    threshold,
}) => {
    const {
        values: { rangeValues },
        setFieldValue,
        setFieldError,
        isValid,
        handleSubmit,
        errors,
    } = useFormik({
        initialValues: {
            rangeValues: getRangeValues(threshold),
        },
        validationSchema,
        onSubmit: () => {
            onConfirm(getScaleThreshold(rangeValues));
        },
    });
    const handleSetError = useCallback(
        (keyValue: string, message: string) => {
            const parts = keyValue.split('-');
            const rangeIndex = parseInt(parts[2], 10) - 1;
            setFieldError(`rangeValues[${rangeIndex}].percent`, message);
        },
        [setFieldError],
    );

    const mappedErrors = useMemo(() => {
        return Array.isArray(errors.rangeValues)
            ? errors.rangeValues.map(error =>
                  typeof error === 'object' && error?.percent
                      ? error.percent
                      : undefined,
              )
            : [];
    }, [errors]);
    return (
        <ConfirmCancelModal
            titleMessage={titleMessage}
            onConfirm={() => handleSubmit()}
            cancelMessage={MESSAGES.cancel}
            confirmMessage={MESSAGES.save}
            maxWidth="xs"
            open={isOpen}
            allowConfirm={isValid && rangeValues.length > 1}
            closeDialog={closeDialog}
            onClose={() => null}
            onCancel={() => {
                closeDialog();
            }}
            id="legend-dialog"
            dataTestId="uslegender-dialog"
        >
            <LegendBuilder
                errors={mappedErrors}
                setFieldError={handleSetError}
                rangeValues={rangeValues}
                onChange={newRangeValues =>
                    setFieldValue('rangeValues', newRangeValues)
                }
            />
        </ConfirmCancelModal>
    );
};

type PropsIcon = {
    onClick: () => void;
};

const AddButton: FunctionComponent<PropsIcon> = ({ onClick }) => {
    const { formatMessage } = useSafeIntl();
    return (
        <Button
            variant="outlined"
            color="primary"
            onClick={onClick}
            size="small"
            startIcon={<Add fontSize="small" />}
        >
            {formatMessage(MESSAGES.createLegend)}
        </Button>
    );
};

const modalWithButton = makeFullModal(LegendBuilderDialog, AddButton);
const modalWithIcon = makeFullModal(LegendBuilderDialog, EditIconButton);

export {
    modalWithButton as AddLegendDialog,
    modalWithIcon as EditLegendDialog,
};
