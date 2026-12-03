import type { ComponentType, SVGProps } from "react";

import {
  CoursesIcon,
  FilmIcon,
  GamingIcon,
  LiveIcon,
  MusicIcon,
  NewsIcon,
  PodcastIcon,
  SportsIcon,
} from "../ui/icons";

/** «Навигатор» sections, like on YouTube. They have no content yet: each opens an empty page. */
export const NAVIGATOR: {
  slug: string;
  label: string;
  icon: ComponentType<SVGProps<SVGSVGElement>>;
}[] = [
  { slug: "music", label: "Музыка", icon: MusicIcon },
  { slug: "movies", label: "Фильмы", icon: FilmIcon },
  { slug: "live", label: "Трансляции", icon: LiveIcon },
  { slug: "gaming", label: "Видеоигры", icon: GamingIcon },
  { slug: "news", label: "Новости", icon: NewsIcon },
  { slug: "sports", label: "Спорт", icon: SportsIcon },
  { slug: "learning", label: "Курсы", icon: CoursesIcon },
  { slug: "podcasts", label: "Подкасты", icon: PodcastIcon },
];
