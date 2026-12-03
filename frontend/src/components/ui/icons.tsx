/* Inline SVG icons (24x24, currentColor). Bundled locally: no icon font, no CDN (strict CSP).
   Paths are simple geometric shapes drawn for this project. */
import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement>;

function Icon({ children, ...props }: IconProps) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={24}
      height={24}
      fill="currentColor"
      aria-hidden="true"
      focusable="false"
      {...props}
    >
      {children}
    </svg>
  );
}

export const MenuIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 6h18v1.5H3zM3 11.25h18v1.5H3zM3 16.5h18V18H3z" />
  </Icon>
);

export const SearchIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M10 3.5a6.5 6.5 0 0 1 5.18 10.43l5.45 5.45-1.06 1.06-5.45-5.45A6.5 6.5 0 1 1 10 3.5Zm0 1.5a5 5 0 1 0 0 10 5 5 0 0 0 0-10Z" />
  </Icon>
);

export const HomeIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 3 3 10.2V21h6.5v-6h5v6H21V10.2L12 3Zm7.5 16.5h-3.5v-6h-8v6H4.5v-8.57L12 4.9l7.5 6.03v8.57Z" />
  </Icon>
);

export const SubscriptionsIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M6 2.5h12V4H6zM4 5.75h16v1.5H4zM3 9h18v12H3V9Zm1.5 1.5v9h15v-9h-15Zm5.5 1.75 5 3.25-5 3.25v-6.5Z" />
  </Icon>
);

export const HistoryIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 3a9 9 0 1 1-8.95 10h1.51A7.5 7.5 0 1 0 6.7 6.7L9 9H3V3l2.64 2.64A8.97 8.97 0 0 1 12 3Zm-.75 4.5h1.5v4.19l3.28 3.28-1.06 1.06-3.72-3.72V7.5Z" />
  </Icon>
);

export const PlaylistIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 5h13v1.5H3zM3 9.5h13V11H3zM3 14h8v1.5H3zM14 13v7l6-3.5L14 13Z" />
  </Icon>
);

export const MyVideosIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 5h18v14H3V5Zm1.5 1.5v11h15v-11h-15Zm5.5 2 5.5 3.5-5.5 3.5v-7Z" />
  </Icon>
);

export const CreateIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M11.25 5h1.5v6.25H19v1.5h-6.25V19h-1.5v-6.25H5v-1.5h6.25V5Z" />
  </Icon>
);

export const UserIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 2a10 10 0 1 1 0 20 10 10 0 0 1 0-20Zm0 1.5a8.5 8.5 0 0 0-6.56 13.9C6.97 15.6 9.33 14.5 12 14.5s5.03 1.1 6.56 2.9A8.5 8.5 0 0 0 12 3.5Zm0 2.5a3.75 3.75 0 1 1 0 7.5A3.75 3.75 0 0 1 12 6Zm0 1.5a2.25 2.25 0 1 0 0 4.5 2.25 2.25 0 0 0 0-4.5Z" />
  </Icon>
);

export const LogoutIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M4 3h9v1.5H5.5v15H13V21H4V3Zm12.47 4.97L20.5 12l-4.03 4.03-1.06-1.06 2.22-2.22H9v-1.5h8.63l-2.22-2.22 1.06-1.06Z" />
  </Icon>
);

export const ThemeIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Zm0 1.5v15a7.5 7.5 0 0 1 0-15Z" />
  </Icon>
);

export const SettingsIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 8.5a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7Zm0 1.5a2 2 0 1 0 0 4 2 2 0 0 0 0-4Zm-1.4-8h2.8l.5 2.6a7.6 7.6 0 0 1 1.9 1.1l2.5-.9 1.4 2.4-2 1.7a7.7 7.7 0 0 1 0 2.2l2 1.7-1.4 2.4-2.5-.9a7.6 7.6 0 0 1-1.9 1.1L13.4 22h-2.8l-.5-2.6a7.6 7.6 0 0 1-1.9-1.1l-2.5.9-1.4-2.4 2-1.7a7.7 7.7 0 0 1 0-2.2l-2-1.7 1.4-2.4 2.5.9a7.6 7.6 0 0 1 1.9-1.1L10.6 2Zm1.2 1.5-.4 2.2-.8.3a6 6 0 0 0-2 1.2l-.7.5-2.1-.7-.5.9 1.7 1.4-.2.8a6.2 6.2 0 0 0 0 2.3l.2.8-1.7 1.4.5.9 2.1-.7.7.5a6 6 0 0 0 2 1.2l.8.3.4 2.2h.4l.4-2.2.8-.3a6 6 0 0 0 2-1.2l.7-.5 2.1.7.5-.9-1.7-1.4.2-.8a6.2 6.2 0 0 0 0-2.3l-.2-.8 1.7-1.4-.5-.9-2.1.7-.7-.5a6 6 0 0 0-2-1.2l-.8-.3-.4-2.2h-.4Z" />
  </Icon>
);

export const UploadIcon = (p: IconProps) => (
  <Icon {...p} viewBox="0 0 24 24">
    <path d="M11.25 16V6.81L7.53 10.53 6.47 9.47 12 3.94l5.53 5.53-1.06 1.06-3.72-3.72V16h-1.5ZM4 15h1.5v3.5h13V15H20v5H4v-5Z" />
  </Icon>
);

export const LikeIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M8 21H3V10h5v11Zm1.5 0V9.6l4.7-6.6c.8-.9 2.3-.5 2.5.7l.1.6-.9 4.7H20a2 2 0 0 1 2 2.3l-1.3 7.5A2.5 2.5 0 0 1 18.2 21H9.5Zm1.5-1.5h7.2c.5 0 .9-.3 1-.8l1.3-7.5a.5.5 0 0 0-.5-.6h-6.9l1.1-5.7-3.2 4.6v10Zm-6.5 0h2v-8h-2v8Z" />
  </Icon>
);

export const DislikeIcon = (p: IconProps) => (
  <Icon {...p} style={{ transform: "rotate(180deg)" }}>
    <path d="M8 21H3V10h5v11Zm1.5 0V9.6l4.7-6.6c.8-.9 2.3-.5 2.5.7l.1.6-.9 4.7H20a2 2 0 0 1 2 2.3l-1.3 7.5A2.5 2.5 0 0 1 18.2 21H9.5Zm1.5-1.5h7.2c.5 0 .9-.3 1-.8l1.3-7.5a.5.5 0 0 0-.5-.6h-6.9l1.1-5.7-3.2 4.6v10Zm-6.5 0h2v-8h-2v8Z" />
  </Icon>
);

export const SaveIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 5h12v1.5H3zM3 9h12v1.5H3zM3 13h8v1.5H3zM17.25 13V9.5h1.5V13H22v1.5h-3.25V18h-1.5v-3.5H14V13h3.25Z" />
  </Icon>
);

export const BackIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M21 11.25H5.87l5.69-5.69-1.06-1.06L3 12l7.5 7.5 1.06-1.06-5.69-5.69H21v-1.5Z" />
  </Icon>
);

export const CheckIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="m9.5 16.2-4.2-4.2-1.06 1.06 5.26 5.26L20.76 7.06 19.7 6 9.5 16.2Z" />
  </Icon>
);

export const FlagIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M5 21V3h1.5v1h12.2l-2.4 4.75L18.7 13.5H6.5V21H5Zm1.5-9h9.8l-1.65-3.25L16.3 5.5H6.5V12Z" />
  </Icon>
);

export const ShieldIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 2 4 5v6.1c0 5 3.4 9.7 8 10.9 4.6-1.2 8-5.9 8-10.9V5l-8-3Zm6.5 9.1c0 4.2-2.8 8.1-6.5 9.3-3.7-1.2-6.5-5.1-6.5-9.3V6.04L12 3.6l6.5 2.44v5.06Z" />
  </Icon>
);

export const ShortsIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M14.6 2.4a4 4 0 0 1 4 6.9l-1.3.7 1.2.7a4 4 0 0 1-.1 6.8l-7.6 4.2a4 4 0 0 1-4-6.9l1.3-.7-1.2-.7a4 4 0 0 1 .1-6.8l7.6-4.2Zm-4.6 6.3v6.6l5.5-3.3-5.5-3.3Z" />
  </Icon>
);

export const MusicIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 3v10.6A4 4 0 1 0 14 17V7h5V3h-7Zm-2 16a2 2 0 1 1 0-4 2 2 0 0 1 0 4Z" />
  </Icon>
);

export const FilmIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 4h18v16H3V4Zm1.5 1.5v2h2v-2h-2Zm0 3.5v2h2V9h-2Zm0 3.5v2h2v-2h-2Zm0 3.5v2.5h2V16h-2Zm13-10.5v2h2v-2h-2Zm0 3.5v2h2V9h-2Zm0 3.5v2h2v-2h-2Zm0 3.5v2.5h2V16h-2ZM8 5.5v13h8v-13H8Z" />
  </Icon>
);

export const LiveIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 10a2 2 0 1 1 0 4 2 2 0 0 1 0-4ZM7.05 7.05l1.06 1.06a5.5 5.5 0 0 0 0 7.78l-1.06 1.06a7 7 0 0 1 0-9.9Zm9.9 0a7 7 0 0 1 0 9.9l-1.06-1.06a5.5 5.5 0 0 0 0-7.78l1.06-1.06ZM4.22 4.22l1.06 1.06a9.5 9.5 0 0 0 0 13.44l-1.06 1.06a11 11 0 0 1 0-15.56Zm15.56 0a11 11 0 0 1 0 15.56l-1.06-1.06a9.5 9.5 0 0 0 0-13.44l1.06-1.06Z" />
  </Icon>
);

export const GamingIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M7 6h10a5 5 0 0 1 0 10h-1l-2 2h-4l-2-2H7A5 5 0 0 1 7 6Zm0 1.5a3.5 3.5 0 0 0 0 7h1.6l2 2h2.8l2-2H17a3.5 3.5 0 0 0 0-7H7ZM7.25 9h1.5v1.25H10v1.5H8.75V13h-1.5v-1.25H6v-1.5h1.25V9ZM15.5 9.5a1 1 0 1 1 0 2 1 1 0 0 1 0-2Zm2 2a1 1 0 1 1 0 2 1 1 0 0 1 0-2Z" />
  </Icon>
);

export const NewsIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 4h15v3h3v11.5A2.5 2.5 0 0 1 18.5 21h-13A2.5 2.5 0 0 1 3 18.5V4Zm1.5 1.5v13c0 .55.45 1 1 1h11.27c-.17-.31-.27-.65-.27-1v-13h-12ZM18 8.5v10a1 1 0 1 0 1.5 0V8.5H18ZM6 7h9v4H6V7Zm0 5.5h9V14H6v-1.5Zm0 3h9V17H6v-1.5Z" />
  </Icon>
);

export const SportsIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 2a10 10 0 1 1 0 20 10 10 0 0 1 0-20Zm0 1.5a8.5 8.5 0 0 0-6.9 3.54l2.1.68L12 6.2l4.8 1.52 2.1-.68A8.5 8.5 0 0 0 12 3.5ZM4.2 8.4A8.47 8.47 0 0 0 3.5 12c0 1.9.62 3.66 1.68 5.08l1.33-1.83-.03-5.04L4.2 8.4Zm15.6 0-2.28 1.81-.03 5.04 1.33 1.83A8.47 8.47 0 0 0 20.5 12c0-1.27-.28-2.48-.7-3.6ZM12 7.7l-3.9 1.24v4.1l2.5 3.46h2.8l2.5-3.46v-4.1L12 7.7Zm-3.25 9.7-1.32 1.8A8.48 8.48 0 0 0 12 20.5c1.67 0 3.22-.48 4.53-1.3l-1.3-1.8H8.75Z" />
  </Icon>
);

export const CoursesIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 3 1 9l11 6 9-4.9V17h1.5V9L12 3Zm0 1.7L19.86 9 12 13.3 4.14 9 12 4.7ZM5 12.18v4.6L12 21l7-4.22v-4.6l-1.5.82v2.94L12 19.25l-5.5-3.31V13l-1.5-.82Z" />
  </Icon>
);

export const PodcastIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M12 2a6 6 0 0 1 6 6v.5h-1.5V8a4.5 4.5 0 0 0-9 0v.5H6V8a6 6 0 0 1 6-6Zm-3 5.5h6v5a3 3 0 0 1-6 0v-5Zm1.5 1.5v3.5a1.5 1.5 0 0 0 3 0V9h-3ZM5 11.5h1.5a5.5 5.5 0 0 0 11 0H19a7 7 0 0 1-6.25 6.96V21h-1.5v-2.54A7 7 0 0 1 5 11.5Z" />
  </Icon>
);

export const CloseIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="m12 10.94 5.47-5.47 1.06 1.06L13.06 12l5.47 5.47-1.06 1.06L12 13.06l-5.47 5.47-1.06-1.06L10.94 12 5.47 6.53l1.06-1.06L12 10.94Z" />
  </Icon>
);

export const PlayIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M8 5.14v13.72a1 1 0 0 0 1.52.85l11.2-6.86a1 1 0 0 0 0-1.7L9.52 4.29A1 1 0 0 0 8 5.14Z" />
  </Icon>
);

export const PauseIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M6 5h4v14H6V5Zm8 0h4v14h-4V5Z" />
  </Icon>
);

export const VolumeIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 9v6h4l5 5V4L7 9H3Zm13.5 3A4.5 4.5 0 0 0 14 7.97v8.05A4.47 4.47 0 0 0 16.5 12ZM14 3.23v2.06a7 7 0 0 1 0 13.42v2.06A9 9 0 0 0 14 3.23Z" />
  </Icon>
);

export const VolumeLowIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M5 9v6h4l5 5V4L9 9H5Zm13.5 3A4.5 4.5 0 0 0 16 7.97v8.05A4.47 4.47 0 0 0 18.5 12Z" />
  </Icon>
);

export const VolumeMuteIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M3 9v6h4l5 5V4L7 9H3Zm18.07 2.93-1.41-1.41L17.5 12.67l-2.16-2.15-1.41 1.41L16.09 14l-2.16 2.15 1.41 1.42 2.16-2.16 2.16 2.16 1.41-1.42L18.91 14l2.16-2.07Z" />
  </Icon>
);

export const FullscreenIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M5 5h5v2H7v3H5V5Zm9 0h5v5h-2V7h-3V5ZM5 14h2v3h3v2H5v-5Zm12 0h2v5h-5v-2h3v-3Z" />
  </Icon>
);

export const ExitFullscreenIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="M8 5h2v5H5V8h3V5Zm6 0h2v3h3v2h-5V5ZM5 14h5v5H8v-3H5v-2Zm9 0h5v2h-3v3h-2v-5Z" />
  </Icon>
);

export const ChevronRightIcon = (p: IconProps) => (
  <Icon {...p}>
    <path d="m9.4 18.4-1.4-1.4 5-5-5-5 1.4-1.4 6.4 6.4-6.4 6.4Z" />
  </Icon>
);
