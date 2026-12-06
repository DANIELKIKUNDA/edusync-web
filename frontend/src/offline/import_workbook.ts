import {unzipSync} from 'fflate';
import {UserFacingError} from '../platform/errors';

export async function checkStudentWorkbook(file: Blob) {
  try {
    const bytes=new Uint8Array(await file.arrayBuffer());
    const parts=unzipSync(bytes,{filter:entry=>entry.originalSize<=512*1024&&
      (entry.name==='[Content_Types].xml'||entry.name==='xl/workbook.xml')});
    if(!parts['[Content_Types].xml']?.length||!parts['xl/workbook.xml']?.length)throw new Error();
  }catch{
    throw new UserFacingError('Ce fichier n’est pas un classeur Excel lisible. Utilisez le modèle officiel EduSync.');
  }
}
