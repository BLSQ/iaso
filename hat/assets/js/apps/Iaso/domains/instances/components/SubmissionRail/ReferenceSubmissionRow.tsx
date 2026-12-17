import React, { FunctionComponent } from 'react';
import BookmarkIcon from '@mui/icons-material/Bookmark';
import BookmarkBorderOutlinedIcon from '@mui/icons-material/BookmarkBorderOutlined';
import { useSafeIntl } from 'bluesquare-components';
import MESSAGES from '../../messages';
import { Instance } from '../../types/instance';
import { RailRow } from './RailRow';
import {
    ReferenceSubmissionContent,
    useHasReferenceSubmission,
} from './ReferenceSubmission';

/** Rail row of the reference submission flag, when it applies */
export const ReferenceSubmissionRow: FunctionComponent<{
    currentInstance: Instance;
}> = ({ currentInstance }) => {
    const { formatMessage } = useSafeIntl();
    const hasReferenceSubmission = useHasReferenceSubmission(currentInstance);
    if (!hasReferenceSubmission) {
        return null;
    }
    const isReference = currentInstance.is_reference_instance;
    const Icon = isReference ? BookmarkIcon : BookmarkBorderOutlinedIcon;
    return (
        <RailRow
            icon={<Icon fontSize="small" />}
            tone={isReference ? 'success' : 'info'}
            label={formatMessage(MESSAGES.referenceSubmissionLabel)}
            state={formatMessage(isReference ? MESSAGES.yes : MESSAGES.no)}
        >
            <ReferenceSubmissionContent currentInstance={currentInstance} />
        </RailRow>
    );
};
