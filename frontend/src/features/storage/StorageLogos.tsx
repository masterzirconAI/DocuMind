/** Small, recognisable marks for each storage option (simplified brand shapes, sized for 20-40 px tiles). */
export function CloudflareMark({ className = "size-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 32" className={className} aria-hidden="true">
      <path fill="#F38020" d="M44.5 29.5H11a5.5 5.5 0 0 1-.8-10.94A11 11 0 0 1 31 12.3a8.6 8.6 0 0 1 13.2 6.9 5.2 5.2 0 0 1 .3 10.3z" />
      <path fill="#FBAE40" d="M48.4 29.5c3.3 0 6-2.7 6-6s-2.7-6-6-6l-.9.1a9 9 0 0 0-3.3-2.6 8.6 8.6 0 0 1 .3 4.6 5.2 5.2 0 0 1 .3 9.9z" />
    </svg>
  );
}

export function AwsMark({ className = "size-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 40" className={className} aria-hidden="true">
      <text x="32" y="22" textAnchor="middle" fontFamily="Arial, Helvetica, sans-serif" fontWeight="700" fontSize="20" fill="#232F3E">aws</text>
      <path d="M12 28c11 7 29 7 40 0" fill="none" stroke="#FF9900" strokeWidth="3.4" strokeLinecap="round" />
      <path d="M48 25.5l5 2.2-2.6 4.6" fill="none" stroke="#FF9900" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function AzureMark({ className = "size-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 48 48" className={className} aria-hidden="true">
      <defs>
        <linearGradient id="az-a" x1="0" x2="1" y1="0" y2="1"><stop offset="0" stopColor="#114A8B" /><stop offset="1" stopColor="#0669BC" /></linearGradient>
        <linearGradient id="az-b" x1="0" x2="1" y1="0" y2="1"><stop offset="0" stopColor="#3CCBF4" /><stop offset="1" stopColor="#2892DF" /></linearGradient>
      </defs>
      <path fill="url(#az-a)" d="M17.3 4h13.2L16.8 44.2a2 2 0 0 1-1.9 1.4H4.6a2 2 0 0 1-1.9-2.7L15.4 5.4A2 2 0 0 1 17.3 4z" />
      <path fill="url(#az-b)" d="M36.4 30.6H15.6a1 1 0 0 0-.7 1.7l13.4 12.5a2 2 0 0 0 1.4.5h11.8z" />
      <path fill="#0078D4" d="M30.5 4h-13a2 2 0 0 0-1.9 1.4L2.8 42.9a2 2 0 0 0 1.9 2.7h10.5l3-8.9 10.8 10.1h9.4l-4-11.4H22.4L30.5 4z" opacity=".35" />
      <path fill="url(#az-b)" d="M32.4 5.4A2 2 0 0 0 30.5 4H15.8a2 2 0 0 1 1.9 1.4L30.4 43a2 2 0 0 1-1.9 2.6h14.7a2 2 0 0 0 1.9-2.7z" />
    </svg>
  );
}
