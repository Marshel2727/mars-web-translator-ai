import { DocsSidebar } from "@/components/DocsSidebar";

export default function DocsLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <div className="w-full max-w-7xl 2xl:max-w-[90rem] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 lg:py-10">
      <div className="flex flex-col lg:flex-row gap-6 lg:gap-10 items-start">
        <DocsSidebar />
        <div className="flex-1 min-w-0 w-full">{children}</div>
      </div>
    </div>
  );
}
