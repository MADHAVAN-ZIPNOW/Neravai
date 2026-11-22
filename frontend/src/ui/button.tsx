import type { ButtonHTMLAttributes } from 'react';

type Variant = 'primary' | 'secondary' | 'danger';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
}

/** Fluent buttons: brand-blue primary, outlined secondary, red danger; 4px corners, semibold label. */
const VARIANTS: Record<Variant, string> = {
  primary: 'bg-[#0f6cbd] text-white hover:bg-[#115ea3] active:bg-[#0f548c] disabled:bg-[#f0f0f0] disabled:text-[#bdbdbd]',
  secondary: 'border border-[#d1d1d1] bg-white text-[#242424] hover:bg-[#f5f5f5] hover:border-[#c7c7c7] active:bg-[#e0e0e0] disabled:text-[#bdbdbd]',
  danger: 'bg-[#c50f1f] text-white hover:bg-[#b10e1c] active:bg-[#960b18] disabled:bg-[#f0f0f0] disabled:text-[#bdbdbd]',
};

export function Button({ variant = 'primary', className = '', type = 'button', ...rest }: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex min-h-10 items-center justify-center gap-2 rounded px-4 text-sm font-semibold transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#0f6cbd] disabled:cursor-not-allowed ${VARIANTS[variant]} ${className}`}
      {...rest}
    />
  );
}
