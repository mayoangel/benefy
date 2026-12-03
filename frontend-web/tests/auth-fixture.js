let session = sessionStorage.getItem('benefy-test-signed-out') ? null : {access_token:'fixture',user:{id:'owner',email:'owner@example.invalid',email_confirmed_at:'2026-01-01T00:00:00Z'}};
let callback;
const post = async (action, payload) => {
  const response = await fetch('/__test-auth/' + action, {method:'POST', body:JSON.stringify(payload)});
  const result = await response.json();
  if (result.data?.session) {
    session = result.data.session;
    callback?.('SIGNED_IN', session);
  }
  return result;
};
export const supabase = {auth:{
  getSession:async()=>({data:{session}}),
  onAuthStateChange:fn=>{callback=fn;return {data:{subscription:{unsubscribe(){if(callback===fn)callback=undefined;}}}};},
  signInWithPassword:credentials=>post('login', credentials),
  signUp:credentials=>post('signup', credentials),
  resend:payload=>post('resend', payload),
  verifyOtp:payload=>post('verify-otp', payload),
  resetPasswordForEmail:(email, options)=>post('reset-password', {email, ...options}),
  updateUser:payload=>post('update-user', payload),
  signOut:async()=>{session=null;callback?.('SIGNED_OUT',null);}
}};
