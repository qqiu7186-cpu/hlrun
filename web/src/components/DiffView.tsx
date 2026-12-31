import { useMemo } from 'react';

export function DiffView({ diff, maxHeight = 460 }: { diff: string; maxHeight?: number }) {
  const rows = useMemo(() => {
    const lines = (diff || '(无代码差异)').split('\n');
    let oldNo = 0;
    let newNo = 0;
    return lines.slice(0, 3500).map((line) => {
      let cls = '';
      if (line.startsWith('+++') || line.startsWith('---')) cls = 'dl-meta';
      else if (line.startsWith('diff --git') || line.startsWith('index ')) cls = 'dl-meta';
      else if (line.startsWith('@@')) {
        cls = 'dl-hunk';
        const m = line.match(/@@ -(\d+)(?:,\d+)? \+(\d+)/);
        if (m) {
          oldNo = parseInt(m[1], 10);
          newNo = parseInt(m[2], 10);
        }
      } else if (line.startsWith('+')) {
        cls = 'dl-add';
        newNo++;
      } else if (line.startsWith('-')) {
        cls = 'dl-del';
        oldNo++;
      } else if (line.startsWith(' ') || line === '') {
        if (oldNo > 0) oldNo++;
        if (newNo > 0) newNo++;
      } else {
        cls = 'dl-meta';
      }
      const aNo = cls === 'dl-add' || cls.startsWith('dl-meta') || cls === 'dl-hunk' ? '' : oldNo || '';
      const bNo = cls === 'dl-del' || cls.startsWith('dl-meta') || cls === 'dl-hunk' ? '' : newNo || '';
      return { line, cls, aNo, bNo };
    });
  }, [diff]);

  return (
    <div className="diff-container" style={{ maxHeight }}>
      <div className="diff-lines">
        {rows.map((r, i) => (
          <div key={i} className={`diff-row ${r.cls}`}>
            <span className="ln">{r.aNo}</span>
            <span className="ln">{r.bNo}</span>
            <span className="code">{r.line || ' '}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
