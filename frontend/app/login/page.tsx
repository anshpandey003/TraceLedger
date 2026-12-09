import AuthPage from "@/components/auth/AuthPage";

type LoginPageProps = {
  searchParams: Promise<{ registered?: string }>;
};

export default async function LoginPage({ searchParams }: LoginPageProps) {
  const params = await searchParams;

  return (
    <AuthPage
      mode="login"
      registered={params.registered === "1"}
    />
  );
}
