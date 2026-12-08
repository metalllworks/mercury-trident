import { BACKGROUNDS, BODY_FRONT, FACE, HEAD } from './art';
import { Avatar, ItemPreview } from './Avatar';

/** Dev-only: every avatar item on the base character, for checking fit. */
export function Gallery() {
  const groups: [string, string[]][] = [
    ['head', Object.keys(HEAD)],
    ['face', Object.keys(FACE)],
    ['body', Object.keys(BODY_FRONT)],
  ];
  return (
    <div className="bg-[#1b1530] p-4">
      <div className="flex flex-wrap gap-3">
        <Avatar look={{ color: '#e2361f', head: null, face: null, body: null, background: null }} size={120} ring />
        <Avatar look={{ color: '#e0457b', head: 'head_crown', face: 'face_glasses', body: 'body_scarf', background: 'bg_space' }} size={120} ring />
        <Avatar look={{ color: '#22c55e', head: 'head_cap', face: 'face_shades', body: 'body_hoodie', background: 'bg_sunset' }} size={120} ring />
        <Avatar look={{ color: '#3b7dd8', head: 'head_astronaut', face: null, body: 'body_jetpack', background: 'bg_galaxy' }} size={120} ring />
        <Avatar look={{ color: '#f59e0b', head: 'head_headphones', face: 'face_visor', body: 'body_labcoat', background: 'bg_lab' }} size={48} />
        <Avatar look={{ color: '#64748b', head: null, face: null, body: null, background: Object.keys(BACKGROUNDS)[0]! }} size={32} />
      </div>
      {groups.map(([slot, ids]) => (
        <div key={slot} className="mt-3 flex flex-wrap gap-2">
          {ids.map((id) => (
            <div key={id} className="w-[100px] text-center text-[10px] text-white/70">
              <div className="rounded bg-black/40"><ItemPreview itemId={id} slot={slot} size={100} /></div>
              {id}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
