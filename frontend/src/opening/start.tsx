import React from 'react';
import {createRoot} from 'react-dom/client';
import '@fontsource-variable/inter';
import './opening.css';
import {dismissBoot} from '../platform/boot';
import {OpeningForm} from './form';

createRoot(document.getElementById('root')!).render(<React.StrictMode><OpeningForm onReady={dismissBoot}/></React.StrictMode>);
