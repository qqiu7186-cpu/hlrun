import { useEffect, useState } from 'react';

export interface Route {
  name: 'overview' | 'new' | 'jobs' | 'experiment' | string;
  expId?: string;
  params: URLSearchParams;
  raw: string;
}

function parseHash(hash: string): Route {
  const clean = hash.replace(/^#/, '') || '/overview';
  const [pathPart, queryPart = ''] = clean.split('?');
  const params = new URLSearchParams(queryPart);
  if (pathPart === '/' || pathPart === '' || pathPart === '/overview') return { name: 'overview', params, raw: clean };
  if (pathPart.startsWith('/new')) return { name: 'new', params, raw: clean };
  if (pathPart.startsWith('/jobs')) return { name: 'jobs', params, raw: clean };
  if (pathPart.startsWith('/exp/')) {
    const expId = decodeURIComponent(pathPart.slice('/exp/'.length).split('/')[0]);
    return { name: 'experiment', expId, params, raw: clean };
  }
  return { name: 'overview', params, raw: clean };
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return route;
}

export function navigate(hash: string) {
  const target = hash.startsWith('#') ? hash : `#${hash.startsWith('/') ? hash : `/${hash}`}`;
  if (window.location.hash === target) {
    window.dispatchEvent(new HashChangeEvent('hashchange'));
  } else {
    window.location.hash = target;
  }
}
