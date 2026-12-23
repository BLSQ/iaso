import { ShortFile } from '../domains/instances/types/instance';

export const imgExtensions: string[] = [
    'jpg',
    'jpeg',
    'png',
    'gif',
    'bmp',
    'tiff',
    'webp',
];
export const videoExtensions: string[] = ['mp4', 'mov'];

export const audioExtensions: string[] = ['mp3', 'wav', 'ogg', 'm4a'];
export const documentExtensions: string[] = [
    'pdf',
    'doc',
    'docx',
    'xls',
    'xlsx',
    'csv',
    'txt',
];

const FILE_SIZE_UNITS = ['B', 'KB', 'MB', 'GB'];

export const formatFileSize = (bytes?: number | null): string => {
    if (bytes === undefined || bytes === null || bytes < 0) return '';
    let size = bytes;
    let unitIndex = 0;
    while (size >= 1024 && unitIndex < FILE_SIZE_UNITS.length - 1) {
        size /= 1024;
        unitIndex += 1;
    }
    const rounded =
        unitIndex < 2 ? Math.round(size) : Math.round(size * 10) / 10;
    return `${rounded} ${FILE_SIZE_UNITS[unitIndex]}`;
};

export type FileName = {
    name: string;
    extension: string;
};

export const getFileName = (path: string): FileName => {
    let tempPath = path;
    if (tempPath.includes('?')) {
        [tempPath] = tempPath.split('?').slice(0);
    }
    let fullFileName = '';
    const fullFileNameArray = tempPath.split('/').slice(-1);
    if (fullFileNameArray && fullFileNameArray.length > 0) {
        [fullFileName] = fullFileNameArray;
    }
    const extensionsArray = fullFileName.match(/\.[0-9a-z]+$/i);
    let extension = '';
    if (extensionsArray) {
        [extension] = extensionsArray;
    }
    const name = fullFileName.replace(extension, '');
    return {
        name,
        extension: extension.replace('.', ''),
    };
};

export type SortedFiles = {
    images: ShortFile[];
    videos: ShortFile[];
    docs: ShortFile[];
    others: ShortFile[];
};

export const getFileType = (fileName: FileName): string => {
    if (imgExtensions.includes(fileName.extension)) {
        return 'image';
    }
    if (videoExtensions.includes(fileName.extension)) {
        return 'video';
    }
    if (documentExtensions.includes(fileName.extension)) {
        return 'document';
    }
    return 'other';
};

export const sortFilesType = (files: ShortFile[]): SortedFiles => {
    const filesList: SortedFiles = {
        images: [],
        videos: [],
        docs: [],
        others: [],
    };
    files.forEach(f => {
        const fileName = getFileName(f.path);
        const fullFile: ShortFile = {
            ...f,
            ...fileName,
        };
        if (imgExtensions.includes(fileName.extension)) {
            filesList.images.push(fullFile);
        } else if (videoExtensions.includes(fileName.extension)) {
            filesList.videos.push(fullFile);
        } else if (documentExtensions.includes(fileName.extension)) {
            filesList.docs.push(fullFile);
        } else {
            filesList.others.push(fullFile);
        }
    });
    return filesList;
};
