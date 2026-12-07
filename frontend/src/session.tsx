import {createContext,useContext,useState} from 'react';
import type {ReactNode} from 'react';
import {useQueryClient} from '@tanstack/react-query';

interface Session { token: string; approver: string; update: (token:string,approver:string)=>void }
const Context = createContext<Session>({token:'',approver:'',update:()=>{}});
export function SessionProvider({children}:{children:ReactNode}){
  const client = useQueryClient();
  const [keys,setKeys] = useState({token:sessionStorage.getItem('retention.operator') || '',approver:sessionStorage.getItem('retention.approver') || ''});
  function update(token:string,approver:string){
    sessionStorage.setItem('retention.operator',token);
    sessionStorage.setItem('retention.approver',approver);
    client.clear();
    setKeys({token,approver});
  }
  return <Context.Provider value={{...keys,update}}>{children}</Context.Provider>;
}
export const useSession = () => useContext(Context);
