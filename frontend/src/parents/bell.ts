import {phoneBell} from '../platform/phone_bell';

export {canRing, type BellConfig} from '../platform/phone_bell';
export const {rings, quiet, isOld, ring} = phoneBell('edusync.parents.bell', 'EduSync Parents');
