import { formatLocal, formatUtc } from "./format";

export default function TimeLabel({ iso }: { iso: string }) {
  return (
    <time dateTime={iso} title={formatUtc(iso)}>
      {formatLocal(iso)}
    </time>
  );
}
