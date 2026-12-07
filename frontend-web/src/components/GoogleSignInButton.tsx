import googleLogo from '../assets/google-g.png';

type Props = {
  busy: boolean;
  disabled: boolean;
  onPress: () => void;
};

export default function GoogleSignInButton({ busy, disabled, onPress }: Props) {
  return (
    <button
      className="google-sign-in-button"
      type="button"
      onClick={onPress}
      disabled={disabled || busy}
      aria-busy={busy}
    >
      <img src={googleLogo} alt="" width={20} height={20} />
      <span>{busy ? 'Abriendo Google…' : 'Continuar con Google'}</span>
    </button>
  );
}
