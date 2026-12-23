import React, { ReactElement, ReactNode } from 'react';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Skeleton from '@mui/material/Skeleton';
import Typography from '@mui/material/Typography';
import { SxStyles } from 'Iaso/types/general';

export type CountTile<Key extends string> = {
    key: Key;
    label: string;
    icon?: ReactNode;
    accentColor?: string;
    count?: number;
    share?: number;
};

const SHARE_BAR_HEIGHT = 3;

const styles = {
    root: {
        display: 'flex',
        alignItems: 'center',
        flexWrap: 'wrap',
        gap: 1,
    },
    title: {
        mr: 1,
    },
    tile: {
        position: 'relative',
        overflow: 'hidden',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 1,
        px: 1.5,
        py: 1,
        borderRadius: 1,
        borderStyle: 'solid',
        backgroundColor: 'background.paper',
        textAlign: 'left',
    },
    label: {
        display: 'flex',
        alignItems: 'center',
        gap: 0.75,
        fontSize: '0.85rem',
        color: 'text.secondary',
    },
    count: {
        fontWeight: 500,
    },
    shareTrack: {
        position: 'absolute',
        left: 0,
        right: 0,
        bottom: 0,
        height: SHARE_BAR_HEIGHT,
        backgroundColor: 'grey.200',
    },
    shareFill: {
        height: '100%',
    },
} satisfies SxStyles;

const getTileSx = (
    tile: CountTile<string>,
    isSelected: boolean,
    tileWidth: number,
) => {
    const hasShare = tile.share !== undefined;
    const borderWidth = isSelected ? 2 : 1;
    return {
        flex: `1 1 ${tileWidth}px`,
        pb: hasShare ? `${8 + SHARE_BAR_HEIGHT}px` : 1,
        borderColor: isSelected ? 'text.primary' : 'divider',
        borderWidth,
        borderBottomWidth: hasShare ? borderWidth : 3,
        borderBottomColor: hasShare ? undefined : tile.accentColor,
    };
};

type Props<Key extends string> = {
    title: string;
    tiles: CountTile<Key>[];
    selectedKey: Key;
    onChange: (key: Key) => void;
    isLoading?: boolean;
    testIdPrefix: string;
    tileWidth?: number;
};

export const CountTiles = <Key extends string>({
    title,
    tiles,
    selectedKey,
    onChange,
    isLoading = false,
    testIdPrefix,
    tileWidth = 160,
}: Props<Key>): ReactElement => (
    <Box sx={styles.root} role="tablist" data-testid={`${testIdPrefix}s`}>
        <Typography variant="body2" sx={styles.title}>
            {title}
        </Typography>
        {tiles.map(tile => {
            const isSelected = tile.key === selectedKey;
            const hasShare = tile.share !== undefined;
            return (
                <ButtonBase
                    key={tile.key}
                    role="tab"
                    aria-selected={isSelected}
                    data-testid={`${testIdPrefix}-${tile.key}`}
                    onClick={() => onChange(tile.key)}
                    sx={{
                        ...styles.tile,
                        ...getTileSx(tile, isSelected, tileWidth),
                    }}
                >
                    <Box component="span" sx={styles.label}>
                        {tile.icon}
                        {tile.label}
                    </Box>
                    <Typography component="span" sx={styles.count}>
                        {isLoading || tile.count === undefined ? (
                            <Skeleton width={24} />
                        ) : (
                            tile.count
                        )}
                    </Typography>
                    {hasShare && (
                        <Box component="span" sx={styles.shareTrack}>
                            <Box
                                component="span"
                                data-testid={`${testIdPrefix}-${tile.key}-share`}
                                sx={{
                                    ...styles.shareFill,
                                    display: 'block',
                                    width: `${Math.round((tile.share ?? 0) * 100)}%`,
                                    backgroundColor:
                                        tile.accentColor ?? 'text.primary',
                                }}
                            />
                        </Box>
                    )}
                </ButtonBase>
            );
        })}
    </Box>
);
